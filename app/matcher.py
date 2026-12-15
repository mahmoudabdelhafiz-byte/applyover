"""Two-stage matching: a fast free keyword score for everything, then an LLM score for the best candidates."""
from __future__ import annotations

import re

from .llm import LLM, llm

STOP = set("a an the and or of for to in on with at by from as is are be we you our your this that will".split())


def tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9#+./]+", (text or "").lower()) if t not in STOP and len(t) > 1}


def keyword_score(profile: dict, job: dict, cfg: dict | None = None) -> tuple[float, list[str]]:
    cfg = cfg or {}
    title = (job.get("title") or "").lower()
    body = f"{job.get('title', '')} {job.get('description', '')}".lower()
    reasons: list[str] = []

    for bad in cfg.get("exclude_keywords", []):
        if re.search(rf"\b{re.escape(bad.lower())}\b", title):
            return 0.0, [f"excluded keyword in title: {bad}"]

    skills = [s.lower() for s in profile.get("skills", []) if s]
    hits = [s for s in skills if re.search(rf"(?<![\w]){re.escape(s)}(?![\w])", body)]
    skill_part = min(1.0, len(hits) / max(5, min(12, len(skills) * 0.4))) if skills else 0.0
    if hits:
        reasons.append("skills: " + ", ".join(hits[:8]))

    targets = (profile.get("target_titles") or []) + (profile.get("titles") or []) + cfg.get("keywords", [])
    title_tokens = tokens(title)
    best = 0.0
    for t in targets:
        tt = tokens(t)
        if tt:
            best = max(best, len(tt & title_tokens) / len(tt))
    if best:
        reasons.append(f"title overlap {int(best * 100)}%")

    loc_part = 0.5
    wanted = [l.lower() for l in cfg.get("locations", [])]
    jl = f"{job.get('location', '')} {'remote' if job.get('remote') else ''}".lower()
    if wanted and jl.strip():
        if any(w in jl or (w == "remote" and "anywhere" in jl) for w in wanted):
            loc_part = 1.0
            reasons.append("location fits")
        else:
            loc_part = 0.15

    score = 100 * (0.45 * skill_part + 0.40 * best + 0.15 * loc_part)
    return round(score, 1), reasons


SCORE_PROMPT = """You are screening a job for a candidate. Be strict and realistic.

CANDIDATE
Headline: {headline}
Years of experience: {years}
Titles: {titles}
Skills: {skills}
Preferred locations: {locations}

JOB
Title: {title}
Company: {company}
Location: {location}
Description:
\"\"\"{description}\"\"\"

Return JSON: {{"score": 0-100, "reasons": [up to 4 short strings why it fits],
"missing": [up to 4 key requirements the candidate lacks], "seniority_fit": "under|match|over"}}
Score guide: 85+ strong fit worth applying, 60-84 reasonable, below 60 skip."""


def score_prompt(profile: dict, job: dict, cfg: dict) -> str:
    return SCORE_PROMPT.format(
        headline=profile.get("headline", ""), years=profile.get("years_experience", ""),
        titles=", ".join(profile.get("titles", [])[:6]), skills=", ".join(profile.get("skills", [])[:40]),
        locations=", ".join(cfg.get("locations", [])), title=job.get("title", ""), company=job.get("company", ""),
        location=job.get("location", ""), description=(job.get("description") or "")[:6000],
    ) + "\n\nReply with valid JSON only, no commentary."


def llm_score(profile: dict, job: dict, cfg: dict, client: LLM | None = None) -> dict | None:
    from .llm import parse_json
    return parse_score(parse_json((client or llm).chat(score_prompt(profile, job, cfg), max_tokens=500, temperature=0.1)))


def parse_score(data) -> dict | None:
    if not isinstance(data, dict) or "score" not in data:
        return None
    try:
        data["score"] = max(0.0, min(100.0, float(data["score"])))
    except (TypeError, ValueError):
        return None
    return data
