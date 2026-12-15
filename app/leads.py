"""B2B outsourcing leads from PUBLIC job listings (rule-based scoring, no AI).

Guard rails:
* only jobs fetched from public sources — never jobs users saved, never who applied where
* talent-pool matching uses only people who opted in to the pool (and verified their email)
* every lead shows its sources so feeds whose terms don't allow this use can be excluded (config: leads.excluded_sources)
"""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime, timezone
from urllib.parse import urlparse

from . import db
from .settings import load_config
from .skills import NOT_GAPS, pretty, user_skill_set

STATUSES = ["new", "researching", "contacted", "meeting", "proposal", "won", "lost", "not_a_fit"]
SUFFIXES = r"\b(inc|incorporated|ltd|limited|llc|l\.l\.c|gmbh|plc|co|company|corp|corporation|fz-?llc|fze|sa|bv|ag|pvt|private)\b\.?"
GULF = ("saudi", "ksa", "riyadh", "jeddah", "dammam", "uae", "dubai", "abu dhabi", "qatar", "doha", "kuwait", "bahrain", "oman", "muscat")
EUROPE = ("uk", "united kingdom", "london", "germany", "berlin", "netherlands", "amsterdam", "ireland", "dublin", "france",
          "spain", "portugal", "poland", "sweden", "denmark", "europe", "emea")


def company_key(name: str) -> str:
    n = re.sub(SUFFIXES, " ", (name or "").lower())
    return re.sub(r"[^a-z0-9]+", "-", n).strip("-")[:80]


def _cfg() -> dict:
    return {"days": 60, "excluded_sources": [], "target_regions": ["gulf", "europe"], "min_score": 0,
            **(load_config().get("leads") or {})}


def _days_since(iso: str | None) -> int:
    try:
        return max(0, (datetime.now(timezone.utc) - datetime.fromisoformat(iso)).days)
    except (TypeError, ValueError):
        return 0


def _region(loc: str) -> str | None:
    l = (loc or "").lower()
    if any(g in l for g in GULF):
        return "gulf"
    if any(e in l for e in EUROPE):
        return "europe"
    return None


def _talent_pool() -> list[dict]:
    out = []
    for uid in db.users_with_consent("talent_pool"):
        u = db.get_user(uid)
        if not u or not u["verified"]:
            continue
        p = db.get_profile(uid)["data"]
        if p:
            out.append({"user_id": uid, "skills": user_skill_set(p),
                        "display_name": u["display_name"] or (p.get("full_name") or "").split(" ")[0],
                        "headline": p.get("headline"), "years": p.get("years_experience")})
    return out


def build_leads() -> list[dict]:
    cfg = _cfg()
    jobs = db.public_jobs_for_leads(int(cfg["days"]), cfg["excluded_sources"])
    groups: dict = {}
    for j in jobs:
        k = company_key(j["company"])
        if k:
            groups.setdefault(k, []).append(j)
    pool = _talent_pool()
    states = db.all_lead_states()
    leads = []
    for key, roles in groups.items():
        skills = Counter(s for r in roles for s in json.loads(r["skills"] or "[]") if s not in NOT_GAPS)
        top = [s for s, _ in skills.most_common(8)]
        days_open = [(_days_since(r["created_at"]) - _days_since(r["last_seen"])) for r in roles]
        reposts = sum(r["reposts"] or 0 for r in roles)
        remote_share = sum(1 for r in roles if r["remote"]) / len(roles)
        regions = Counter(filter(None, (_region(r["location"]) for r in roles)))
        # talent fit: pool members who have at least half of this company's top skills
        need = set(top[:6])
        fits = [t for t in pool if need and len(need & t["skills"]) >= max(1, len(need) // 2)]

        parts = {
            "volume": round(25 * min(len(roles), 8) / 8),
            "hard_to_fill": round(min(30, 20 * min(max(days_open), 45) / 45 + (10 if reposts else 0))),
            "talent_fit": round(25 * min(len(fits), 5) / 5),
            "remote": round(10 * remote_share),
            "region": 10 if any(r in regions for r in cfg["target_regions"]) else 0,
        }
        st = states.get(key) or {}
        sources = sorted({r["source"] for r in roles})
        leads.append({
            "key": key, "company": Counter(r["company"].strip() for r in roles).most_common(1)[0][0],
            "score": min(100, sum(parts.values())), "parts": parts,
            "open_roles": len(roles), "max_days_open": max(days_open), "reposts": reposts,
            "remote_share": round(100 * remote_share), "regions": [r for r, _ in regions.most_common()],
            "top_skills": top, "talent_matches": len(fits), "sources": sources,
            "careers_url": _careers_url(roles), "status": st.get("status") or "new",
            "next_action": st.get("next_action"), "updated_at": st.get("updated_at"),
            "_roles": roles, "_fits": fits,
        })
    leads.sort(key=lambda l: -l["score"])
    return leads


def _careers_url(roles: list[dict]) -> str | None:
    for r in roles:
        u = r.get("apply_url") or r.get("url") or ""
        p = urlparse(u)
        host = p.netloc.lower()
        if "greenhouse.io" in host or "lever.co" in host or "ashbyhq.com" in host or "workable.com" in host:
            parts = [x for x in p.path.split("/") if x]
            return f"{p.scheme}://{p.netloc}/{parts[0]}" if parts else u
    return None


def public(lead: dict) -> dict:
    return {k: v for k, v in lead.items() if not k.startswith("_")}


def detail(lead: dict) -> dict:
    d = public(lead)
    d["roles"] = sorted(({"title": r["title"], "location": r["location"], "url": r["url"], "remote": bool(r["remote"]),
                          "salary": r["salary"], "source": r["source"], "reposts": r["reposts"] or 0,
                          "days_open": _days_since(r["created_at"]) - _days_since(r["last_seen"]),
                          "skills": json.loads(r["skills"] or "[]")[:8]} for r in lead["_roles"]),
                        key=lambda x: -x["days_open"])
    need = set(lead["top_skills"][:6])
    d["talent"] = sorted(({"user_id": t["user_id"], "display_name": t["display_name"], "headline": t["headline"],
                           "years": t["years"], "covers": sorted(need & t["skills"])} for t in lead["_fits"]),
                         key=lambda t: -len(t["covers"]))[:25]
    st = db.get_lead(lead["key"]) or {}
    d.update({"website": st.get("website"), "contact_channel": st.get("contact_channel"), "notes": db.lead_notes(lead["key"])})
    return d


PITCH_PROMPT = """Write a short, specific B2B outreach email from Barmageyat (an IT outsourcing company) to {company}.
Facts you may use (do not invent anything else):
- They are hiring: {roles}
- Some roles have been open for up to {days} days{reposts}.
- Skills they need: {skills}
- Barmageyat currently has {n} pre-vetted professionals matching these skills{remote}.
Tone: helpful, not salesy, 120-170 words. Offer a 20-minute call. Do not mention any candidate by name.
Do not claim the roles are hard to fill — just note they've been open for a while if relevant. Sign off as "The Barmageyat Team"."""


def pitch(lead: dict, client) -> str:
    roles = ", ".join(sorted({r["title"] for r in lead["_roles"]})[:5])
    skills = [pretty(s) for s in lead["top_skills"]]
    text = client.chat(PITCH_PROMPT.format(company=lead["company"], roles=roles, days=lead["max_days_open"],
                                           reposts=" and some were re-posted" if lead["reposts"] else "",
                                           skills=", ".join(skills[:6]), n=lead["talent_matches"],
                                           remote=" who can work remotely" if lead["remote_share"] else ""),
                       temperature=0.5, max_tokens=500) if client and client.enabled else None
    if text:
        return text.strip()
    return (f"Subject: Support for your open {skills[0] if skills else 'IT'} roles\n\n"
            f"Hello {lead['company']} team,\n\n"
            f"We noticed you're hiring for {roles}. Barmageyat is an IT outsourcing company, and we currently have "
            f"{lead['talent_matches']} pre-vetted professionals with {', '.join(skills[:4])} experience"
            f"{' who work remotely' if lead['remote_share'] else ''}.\n\n"
            "If it would help to fill these roles faster — on a contract, project or dedicated-team basis — "
            "we'd be glad to share profiles. Would a 20-minute call next week suit you?\n\n"
            "Best regards,\nThe Barmageyat Team")
