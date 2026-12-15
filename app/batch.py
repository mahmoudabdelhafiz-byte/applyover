"""Nightly AI scoring through the Gemini Batch API (half the normal price).

Flow
  1. `submit_scoring()` (cron, nightly): every new match gets its free keyword score right away. The ones that
     qualify for an AI score are sent to Gemini as ONE batch instead of one call each. They are marked
     `ai_pending` so the dashboard can say "AI score on the way".
  2. `collect()` (cron, every 15-30 min): checks open batches; when one is done, the AI scores, reasons and
     missing skills replace the keyword scores. Failed or expired items simply keep their keyword score.

Only the shared service key is batched. Users with their own AI key, and "Find jobs now" in the dashboard,
still score instantly. If batching isn't possible (other provider, API error) scoring falls back to the
normal one-call-at-a-time path, so nothing is lost.
"""
from __future__ import annotations

import calendar
import logging
import time

import httpx

from . import db
from .settings import env, load_config

log = logging.getLogger("batch")

API = "https://generativelanguage.googleapis.com/v1beta"
SYSTEM = "You are a precise career assistant."
DONE_OK = {"JOB_STATE_SUCCEEDED", "BATCH_STATE_SUCCEEDED"}
DONE_BAD = {"JOB_STATE_FAILED", "JOB_STATE_CANCELLED", "JOB_STATE_EXPIRED",
            "BATCH_STATE_FAILED", "BATCH_STATE_CANCELLED", "BATCH_STATE_EXPIRED"}


def settings() -> dict:
    return {"enabled": True, "max_requests": 1500, "max_wait_hours": 30} | (load_config().get("ai_batch") or {})


def available() -> bool:
    """Batching works when it's switched on and the shared key is a Gemini key."""
    return bool(settings()["enabled"] and "generativelanguage.googleapis.com" in env("LLM_BASE_URL")
                and env("LLM_API_KEY") not in ("", "none") and env("LLM_MODEL"))


def _headers() -> dict:
    return {"x-goog-api-key": env("LLM_API_KEY"), "Content-Type": "application/json"}


def _model() -> str:
    m = env("LLM_MODEL")
    return m if m.startswith("models/") else f"models/{m}"


def _request(prompt: str) -> dict:
    return {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "systemInstruction": {"parts": [{"text": SYSTEM}]},
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 500, "responseMimeType": "application/json"}}


# ------------------------------------------------------------------ Gemini Batch API
def create(entries: list[dict], label: str) -> str:
    body = {"batch": {"display_name": label, "input_config": {"requests": {"requests": [
        {"request": _request(e["prompt"]), "metadata": {"key": e["key"]}} for e in entries]}}}}
    r = httpx.post(f"{API}/{_model()}:batchGenerateContent", json=body, headers=_headers(), timeout=120)
    r.raise_for_status()
    return r.json()["name"]


def get(name: str) -> dict:
    r = httpx.get(f"{API}/{name}", headers=_headers(), timeout=60)
    r.raise_for_status()
    return r.json()


def cancel(name: str) -> None:
    try:
        httpx.post(f"{API}/{name}:cancel", headers=_headers(), timeout=60)
    except Exception as e:  # noqa: BLE001
        log.warning("cancel %s failed: %s", name, e)


def state_of(job: dict) -> str:
    # the docs show the state in more than one place; accept all of them
    return (job.get("metadata") or {}).get("state") or job.get("state") or ""


def results_of(job: dict) -> list[dict]:
    for holder in (job.get("response"), job.get("dest"), (job.get("metadata") or {}).get("output"), job.get("output")):
        if not isinstance(holder, dict):
            continue
        inl = holder.get("inlinedResponses")
        if isinstance(inl, dict):
            inl = inl.get("inlinedResponses")
        if isinstance(inl, list):
            return inl
    return []


def text_of(resp: dict) -> str:
    try:
        parts = resp["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError, TypeError):
        return ""
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))


# ------------------------------------------------------------------ nightly submit
def submit_scoring() -> dict:
    """Keyword-score all new matches and send the AI-eligible ones to Gemini as batches."""
    from .llm import client_for
    from .matcher import llm_score
    from .pipeline import score_user

    cfg = load_config()
    if not available():
        from .pipeline import score_all
        return {"mode": "instant", **score_all()}
    deferred: list[dict] = []
    users = db.users_with_status("new")
    instant = 0
    for uid in users:
        r = score_user(uid, 500, cfg, deferred=deferred)
        instant += r["scored"] - sum(1 for d in deferred if d["user_id"] == uid)

    # respect the global daily AI cap: whatever doesn't fit keeps its keyword score
    room = max(0, cfg["limits"]["ai_calls_global_per_day"] - db.ai_calls_global_today())
    over, deferred = deferred[room:], deferred[:room]
    for d in over:
        db.update_match(d["match_id"], **d["fields"])

    sent, batches, fallback = 0, [], 0
    size = int(settings()["max_requests"])
    for i in range(0, len(deferred), size):
        chunk = deferred[i:i + size]
        for d in chunk:
            d["key"] = f"m{d['match_id']}"
        try:
            name = create(chunk, f"applyover-scores-{time.strftime('%Y%m%d-%H%M')}-{i // size}")
        except Exception as e:  # noqa: BLE001 -> score this chunk the normal way
            log.warning("batch submit failed (%s); scoring instantly", e)
            for d in chunk:
                u = db.get_user(d["user_id"])
                res = llm_score(db.get_profile(d["user_id"])["data"], db.get_match(d["user_id"], d["match_id"]) or {},
                                {"locations": []}, client_for(u)) if u else None
                db.update_match(d["match_id"], **_apply(d["fields"], res, d["min_score"]))
                fallback += 1
            continue
        db.save_batch(name, "gemini", env("LLM_MODEL"),
                      {d["key"]: [d["user_id"], d["match_id"], d["min_score"]] for d in chunk})
        for d in chunk:
            db.update_match(d["match_id"], ai_pending=1, **d["fields"])
            db.ai_incr(d["user_id"])  # still counts toward the user's and the global daily AI caps
        sent += len(chunk)
        batches.append(name)
    return {"mode": "batch", "users": len(users), "keyword_only": instant + len(over), "batched": sent,
            "batches": batches, "instant_fallback": fallback}


def _apply(fields: dict, res: dict | None, min_score: float) -> dict:
    if not res:
        return fields
    out = dict(fields)
    out["score"] = res["score"]
    out["score_reasons"] = res.get("reasons") or fields.get("score_reasons") or []
    out["missing_skills"] = res.get("missing") or fields.get("missing_skills") or []
    out["status"] = "ready" if res["score"] >= min_score else "low_match"
    return out


# ------------------------------------------------------------------ collect results
def collect() -> dict:
    from .llm import parse_json
    from .matcher import parse_score

    out = {"checked": 0, "finished": 0, "updated": 0}
    if not env("LLM_API_KEY"):
        return out
    max_age = float(settings()["max_wait_hours"]) * 3600
    for b in db.open_batches():
        out["checked"] += 1
        try:
            job = get(b["name"])
        except Exception as e:  # noqa: BLE001
            log.warning("batch %s status failed: %s", b["name"], e)
            continue
        state = state_of(job)
        db.set_batch_state(b["name"], state or "unknown")
        age = time.time() - calendar.timegm(time.strptime(b["created_at"][:19], "%Y-%m-%dT%H:%M:%S"))
        if state not in DONE_OK | DONE_BAD:
            if age > max_age:  # stuck: give up, keep keyword scores
                cancel(b["name"])
                db.clear_ai_pending([v[1] for v in b["keys"].values()])
                db.finish_batch(b["name"], "GAVE_UP", 0, b["requests"])
                out["finished"] += 1
            continue
        ok = 0
        if state in DONE_OK:
            for item in results_of(job):
                key = ((item.get("metadata") or {}).get("key")) or item.get("key")
                ref = b["keys"].get(key)
                if not ref or item.get("error"):
                    continue
                res = parse_score(parse_json(text_of(item.get("response") or {})))
                if not res:
                    continue
                uid, mid, min_score = ref
                m = db.get_match(uid, mid)
                if not m or m.get("status") not in ("ready", "low_match"):
                    continue  # the user already acted on it (approved, applied, hidden): leave it alone
                db.update_match(mid, ai_pending=0, **_apply({}, res, min_score))
                ok += 1
        db.clear_ai_pending([v[1] for v in b["keys"].values()])
        db.finish_batch(b["name"], state, ok, b["requests"] - ok)
        out["finished"] += 1
        out["updated"] += ok
    return out
