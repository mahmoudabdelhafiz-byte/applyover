"""CV check score and market gap analysis — 100% rule-based, no AI calls."""
from __future__ import annotations

import re
from collections import Counter
from datetime import date

from . import db
from .skills import NOT_GAPS, extract_skills, resources_for, user_skill_set

WEAK = ["responsible for", "duties included", "duties include", "worked on", "helped with", "helped to", "involved in",
        "assisted in", "assisted with", "participated in", "tasked with", "in charge of"]
SECTIONS = {
    "summary": r"\b(summary|profile|objective|about me|professional summary)\b",
    "experience": r"\b(experience|employment|work history|career history|professional background)\b",
    "education": r"\b(education|qualifications?|academic|degree)\b",
    "skills": r"\b(skills|competenc(y|ies)|technical expertise|core strengths)\b",
}
RANGE = re.compile(r"((?:19|20)\d{2})\s*(?:-|–|—|to|until)\s*((?:19|20)\d{2}|present|current|now|date|today)", re.I)
PERSONAL = re.compile(r"date of birth|\bdob\b|marital status|religion|passport (?:no|number)", re.I)


# ------------------------------------------------------------------ gaps
def gap_analysis(user_id: int, profile: dict) -> dict:
    jobs = [set(j) for j in db.job_skills_for_user(user_id) if j]
    n = len(jobs)
    have = user_skill_set(profile)
    learning = {s.lower() for s in profile.get("learning_skills", [])}
    ignored = {s.lower() for s in profile.get("ignored_skills", [])}
    counts = Counter(sk for j in jobs for sk in j)
    demand = []
    for sk, c in counts.most_common(60):
        status = "have" if sk in have else "learning" if sk in learning else "ignored" if sk in ignored else "gap"
        demand.append({"skill": sk, "jobs": c, "pct": round(100 * c / n) if n else 0, "status": status})
    gaps = [d for d in demand if d["status"] == "gap" and d["skill"] not in NOT_GAPS and d["jobs"] >= 2 and d["pct"] >= 10][:12]
    strengths = [d for d in demand if d["status"] == "have"][:10]
    cover = [len(j & have) / len(j) for j in jobs if j]
    plan = []
    for sk in sorted(learning, key=lambda s: -counts.get(s, 0)):
        plan.append({"skill": sk, "pct": round(100 * counts.get(sk, 0) / n) if n else 0, "resources": resources_for(sk)})
    return {"jobs_analyzed": n, "coverage": round(100 * sum(cover) / len(cover)) if cover else None,
            "gaps": gaps, "strengths": strengths, "learning_plan": plan, "demand": demand[:25],
            "enough_data": n >= 5}


# ------------------------------------------------------------------ CV check
def _check(cid, label, points, maximum, tip="", examples=None):
    return {"id": cid, "label": label, "points": round(points, 1), "max": maximum, "ok": points >= maximum * 0.8,
            "tip": tip, "examples": examples or []}


def cv_check(profile: dict, cv_text: str, cv_name: str | None, gaps: dict | None = None) -> dict:
    text = cv_text or ""
    low = text.lower()
    words = len(re.findall(r"\w+", text))
    lines = [l.strip(" \t-•*▪●◦·") for l in text.splitlines() if l.strip()]
    checks = []

    # 1. contact details
    email = bool(re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text))
    phone = bool(re.search(r"\+?\d[\d\s().-]{7,}\d", text))
    linkedin = "linkedin.com/" in low
    pts = 4 * email + 3 * phone + 3 * linkedin
    missing = [n for n, ok in (("email", email), ("phone number", phone), ("LinkedIn URL", linkedin)) if not ok]
    checks.append(_check("contact", "Contact details", pts, 10, f"Add your {', '.join(missing)} at the top." if missing else ""))

    # 2. length
    if 300 <= words <= 1100:
        pts, tip = 10, ""
    elif 1100 < words <= 1600:
        pts, tip = 6, f"About {words} words — aim for 2 pages. Cut older or less relevant roles to one line each."
    elif words > 1600:
        pts, tip = 2, f"About {words} words — recruiters skim for ~30 seconds. Keep it to 2 pages."
    else:
        pts, tip = 3, f"Only about {words} words — add achievements and skills for each role."
    checks.append(_check("length", "Length", pts, 10, tip))

    # 3. sections
    found = [k for k, rx in SECTIONS.items() if re.search(rx, low)]
    miss = [k for k in SECTIONS if k not in found]
    checks.append(_check("sections", "Standard sections", 15 * len(found) / 4, 15,
                         f"Add clear headings for: {', '.join(miss)}. ATS systems look for standard section names." if miss else ""))

    # 4. quantified achievements
    # achievement-like lines: 6+ words, not a comma-separated skills list
    body = [l for l in lines if len(l.split()) >= 6 and l.count(",") < 4]
    numbered = [l for l in body if re.search(r"\d|%", l)]
    ratio = len(numbered) / len(body) if body else 0
    no_num = [l for l in body if not re.search(r"\d|%", l)][:4]
    checks.append(_check("numbers", "Measurable results", 15 * min(1, ratio / 0.3), 15,
                         "" if ratio >= 0.3 else f"Only {round(100 * ratio)}% of your lines include a number. Add results: "
                         "how many users, how much faster, what budget, what % improvement.",
                         [f"Add a number or result: “{l[:110]}”" for l in no_num] if ratio < 0.3 else []))

    # 5. strong verbs
    weak_lines = [l for l in lines if any(w in l.lower() for w in WEAK)]
    checks.append(_check("verbs", "Strong action verbs", max(0, 10 - 2 * max(0, len(weak_lines) - 1)), 10,
                         "" if len(weak_lines) <= 1 else "Replace “responsible for / worked on / helped” with what you did: "
                         "Led, Built, Delivered, Reduced, Automated, Migrated…",
                         [f"Start with an action verb: “{l[:110]}”" for l in weak_lines[:4]]))

    # 6. dates and gaps
    ranges = []
    for a, b in RANGE.findall(text):
        end = date.today().year if not b[0].isdigit() else int(b)
        ranges.append((int(a), end, not b[0].isdigit()))
    tip, pts = "", 10
    if not ranges:
        pts, tip = 2, "Add start and end dates (month/year) to every role."
    else:
        ranges.sort()
        gaps_found = []
        for (s1, e1, _), (s2, e2, _) in zip(ranges, ranges[1:]):
            if s2 - e1 >= 2:
                gaps_found.append(f"{e1}–{s2}")
        latest_end = max(e for _, e, _ in ranges)
        current = any(c for *_, c in ranges)
        if gaps_found:
            pts -= 3
            tip = f"Possible gap(s): {', '.join(gaps_found)}. Add a line explaining them (study, freelance, family, relocation)."
        if not current and latest_end < date.today().year - 1:
            pts -= 3
            tip = (tip + " " if tip else "") + "Your most recent role ends before last year — if you are working now, mark it “Present”."
    checks.append(_check("dates", "Dates & timeline", max(0, pts), 10, tip))

    # 7. market keywords
    cv_skills = set(extract_skills(text))
    market = [d["skill"] for d in (gaps or {}).get("demand", []) if d["skill"] not in NOT_GAPS][:12]
    if market:
        present = [s for s in market if s in cv_skills]
        absent = [s for s in market if s not in cv_skills]
        pts = 20 * len(present) / len(market)
        tip = (f"Your CV mentions {len(present)} of the {len(market)} skills most requested in your target jobs. "
               f"If you have them, add: {', '.join(absent[:6])}.") if absent else ""
    else:
        pts, tip = 10, "We'll compare your CV with the skills employers ask for once you have a few job matches."
    checks.append(_check("keywords", "Keywords employers search for", pts, 20, tip))

    # 8. confirmed skills missing from the CV text
    confirmed_not_in_cv = sorted(user_skill_set(profile) & set(extract_skills(" ".join(profile.get("skills", [])))) - cv_skills)
    checks.append(_check("hidden", "Skills you have but your CV doesn't show", 5 if not confirmed_not_in_cv else 2, 5,
                         f"Your profile lists {', '.join(confirmed_not_in_cv[:8])} but your CV file doesn't — add them so employers see them."
                         if confirmed_not_in_cv else ""))

    # 9. personal details
    personal = PERSONAL.search(text)
    checks.append(_check("personal", "Unnecessary personal details", 5 if not personal else 3, 5,
                         "Date of birth, marital status, religion or passport numbers aren't needed by most international "
                         "employers. Keep nationality / visa status if relevant for Gulf roles." if personal else ""))

    total = round(sum(c["points"] for c in checks))
    grade = "Excellent" if total >= 85 else "Good" if total >= 70 else "Needs work" if total >= 50 else "Weak"
    notes = []
    if cv_name and cv_name.lower().endswith(".txt"):
        notes.append("Upload a PDF or Word version for applications — a .txt file looks unprofessional to recruiters.")
    return {"score": total, "grade": grade, "checks": checks, "words": words, "notes": notes}
