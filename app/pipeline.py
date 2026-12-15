"""Multi-user pipeline in short, resumable steps (cron friendly):

  search : collect every active user's target titles -> fetch each source ONCE -> shared job pool
  match  : for each user, keyword-score new pool jobs -> create matches above the prefilter
  score  : round-robin over users, AI-score a few matches each (quota aware) -> letters -> 'ready'
"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import db
from .letters import draft_cover_letter
from .llm import QuotaLLM, client_for
from .matcher import keyword_score, llm_score
from .settings import load_config
from .sources import SOURCES, Query

log = logging.getLogger("pipeline")

# These sources download a full feed and filter locally: call them once with all keywords.
FEED_SOURCES = {"remoteok", "arbeitnow", "greenhouse", "lever", "ashby", "workable"}


def user_search_prefs(profile: dict, cfg: dict) -> dict:
    s = cfg["search"]
    titles = profile.get("search_titles") or profile.get("target_titles") or (profile.get("titles") or [])[:3]
    return {
        "keywords": [t.strip() for t in titles if t and t.strip()][:6],
        "locations": profile.get("search_locations") or s["default_locations"],
        "exclude_keywords": profile.get("exclude_keywords") or s["exclude_keywords"],
        "min_score": float(profile.get("min_score") or s["min_score"]),
    }


def collect_queries(cfg: dict) -> tuple[list[str], list[str]]:
    kws, locs = {}, {}
    for uid in db.active_user_ids(cfg["search"]["active_user_days"]):
        prefs = user_search_prefs(db.get_profile(uid)["data"], cfg)
        for k in prefs["keywords"]:
            kws[k.lower()] = kws.get(k.lower(), 0) + 1
        for l in prefs["locations"]:
            locs[l] = locs.get(l, 0) + 1
    top = lambda d, n: [k for k, _ in sorted(d.items(), key=lambda x: -x[1])][:n]  # noqa: E731
    return top(kws, cfg["search"]["max_keywords_per_run"]), top(locs, 8)


def run_search() -> dict:
    cfg = load_config()
    keywords, locations = collect_queries(cfg)
    if not keywords:
        return {"skipped": "no active users with a CV"}
    run_id = db.start_run("search")
    try:
        base = dict(locations=locations, limit=cfg["search"]["max_jobs_per_source"],
                    companies=cfg.get("target_companies", {}),
                    extra={"adzuna_countries": cfg.get("adzuna_countries", ["gb"]), "linkedin_easy_apply_only": True})
        tasks = []
        for name, on in cfg["sources"].items():
            if not on or name not in SOURCES:
                continue
            if name in FEED_SOURCES:
                tasks.append((name, Query(keywords=keywords, **base)))
            else:
                for i in range(0, len(keywords), 5):
                    tasks.append((name, Query(keywords=keywords[i:i + 5], **base)))
        counts, new = {}, 0
        with ThreadPoolExecutor(max_workers=3) as pool:
            futs = {pool.submit(SOURCES[n], q): n for n, q in tasks}
            for f in as_completed(futs):
                n = futs[f]
                try:
                    jobs = f.result()
                except Exception as e:  # noqa: BLE001
                    counts[n] = f"error: {e}"[:100]
                    continue
                if isinstance(counts.get(n), int) or n not in counts:
                    counts[n] = (counts.get(n) or 0) + len(jobs)
                for j in jobs:
                    new += db.upsert_job(j)[1]
        summary = {"keywords": len(keywords), "new_jobs": new, "sources": counts}
        db.finish_run(run_id, "done", summary)
        return summary
    except Exception as e:  # noqa: BLE001
        db.finish_run(run_id, "error", str(e))
        raise


def match_user(user_id: int, cfg: dict | None = None) -> int:
    cfg = cfg or load_config()
    profile = db.get_profile(user_id)["data"]
    if not profile:
        return 0
    prefs = user_search_prefs(profile, cfg)
    scfg = {"locations": prefs["locations"], "exclude_keywords": prefs["exclude_keywords"], "keywords": prefs["keywords"]}
    added = 0
    for job in db.recent_jobs_unmatched(user_id, cfg["search"]["job_max_age_days"]):
        ks, reasons = keyword_score(profile, job, scfg)
        saved_by_user = job.get("added_by") == user_id
        if ks >= cfg["search"]["prefilter_score"] or saved_by_user:
            added += db.add_match(user_id, job["id"], ks, reasons)
    return added


def match_all() -> dict:
    cfg = load_config()
    users = db.active_user_ids(cfg["search"]["active_user_days"])
    return {"users": len(users), "new_matches": sum(match_user(u, cfg) for u in users)}


def score_user(user_id: int, batch: int, cfg: dict, deferred: list | None = None) -> dict:
    """Cost-aware scoring:
    * every match gets the free keyword score + free skill gaps (job skills minus the user's skills)
    * only the best keyword matches get an AI score, up to the plan's ai_scores_per_day
    * NO cover letters here: they are written when the user opens or approves a job (most never are)"""
    import json as _json

    from .skills import user_skill_set
    user = db.get_user(user_id)
    prof = db.get_profile(user_id)
    if not user or not prof["data"]:
        return {"scored": 0, "ready": 0, "ai": 0}
    profile = prof["data"]
    prefs = user_search_prefs(profile, cfg)
    client = client_for(user)
    lim = cfg["limits"]
    from .plans import limits_for
    plan_lim = limits_for(user)
    ai_key = f"aiscore:{user_id}:{db.today()}"
    ai_used = int(db.kv_get(ai_key, "0") or 0)
    if not db.active_within(user, int(plan_lim.get("ai_active_days", 14))):
        ai_used = plan_lim["ai_scores_per_day"]  # away for a while: free keyword scores only until they come back
    have = user_skill_set(profile)
    scored = ready = ai = 0
    for m in db.list_matches(user_id, status="new", limit=batch):  # best keyword matches first
        ks = m.get("keyword_score") or 0
        job = db.get_job(m["job_id"]) or {}
        job_skills = _json.loads(job.get("skills") or "[]")
        score, reasons = ks, m["score_reasons"]
        missing = [sk for sk in job_skills if sk not in have][:6]
        eligible = ks >= lim["ai_score_min_keyword"] and ai_used < plan_lim["ai_scores_per_day"]
        if eligible and deferred is not None and isinstance(client, QuotaLLM) and super(QuotaLLM, client).enabled:
            # nightly batch: keyword score now, AI score when the batch comes back (half price)
            from .matcher import score_prompt
            deferred.append({"user_id": user_id, "match_id": m["id"], "min_score": prefs["min_score"],
                             "prompt": score_prompt(profile, m, {"locations": prefs["locations"]}),
                             "fields": {"score": ks, "score_reasons": m["score_reasons"], "missing_skills": missing,
                                        "status": "ready" if ks >= prefs["min_score"] else "low_match"}})
            ai_used += 1
            ai += 1
            continue
        if client.enabled and eligible:
            res = llm_score(profile, m, {"locations": prefs["locations"]}, client)
            ai_used += 1
            ai += 1
            if res:
                score, reasons = res["score"], res.get("reasons", []) or reasons
                missing = res.get("missing", []) or missing
        fields = {"score": score, "score_reasons": reasons, "missing_skills": missing,
                  "status": "ready" if score >= prefs["min_score"] else "low_match"}
        ready += fields["status"] == "ready"
        db.update_match(m["id"], **fields)
        scored += 1
    if ai:
        db.kv_set(ai_key, str(int(db.kv_get(ai_key, "0") or 0) + ai))
    return {"scored": scored, "ready": ready, "ai": ai}


def ensure_letter(user: dict, match: dict) -> str:
    """Write the cover letter on demand (open / approve) and keep it.
    Within the plan's monthly AI-letter allowance the AI writes it; after that a good template is used."""
    if match.get("cover_letter"):
        return match["cover_letter"]
    from .plans import count_letter, letter_allowance
    prof = db.get_profile(user["id"])
    use_ai, _ = letter_allowance(user)
    letter = draft_cover_letter(prof["data"], prof["cv_text"], match, client_for(user) if use_ai else _NoAI())
    if use_ai:
        count_letter(user)
    db.update_match(match["id"], cover_letter=letter)
    return letter


class _NoAI:
    enabled = False

    def chat(self, *a, **k):
        return None


def score_all(time_budget: int = 240) -> dict:
    """Round-robin: each user gets `score_batch_per_user` per pass, until time runs out."""
    cfg = load_config()
    batch = cfg["limits"]["score_batch_per_user"]
    started, total, ready = time.time(), 0, 0
    users = db.users_with_status("new")
    for uid in users:
        if time.time() - started > time_budget:
            break
        r = score_user(uid, batch, cfg)
        total += r["scored"]
        ready += r["ready"]
    return {"users": len(users), "scored": total, "ready": ready}


def refresh_user(user_id: int) -> dict:
    """'Find jobs now' for one user: match the existing pool and score a first batch."""
    cfg = load_config()
    added = match_user(user_id, cfg)
    r = score_user(user_id, cfg["limits"]["score_batch_per_user"], cfg)
    return {"new_matches": added, **r}
