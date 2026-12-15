"""'What are you looking for?' questionnaire: options, validation, role families, salary normalisation."""
from __future__ import annotations

import re

from .settings import load_config

WORK_MODES = {"remote": "Remote · عن بُعد", "hybrid": "Hybrid · هجين", "onsite": "On-site · من المقر"}
EMPLOYMENT = {"full-time": "Full-time · دوام كامل", "contract": "Contract · عقد", "freelance": "Freelance / projects · عمل حر",
              "part-time": "Part-time · دوام جزئي"}
LEVELS = {"entry": "Entry (0–2 yrs)", "mid": "Mid (3–5 yrs)", "senior": "Senior (6–10 yrs)", "lead": "Lead / Principal",
          "manager": "Manager", "director": "Director / Head of", "executive": "Executive (CIO/CTO/VP)"}
AVAILABILITY = {"now": "Immediately", "1m": "Within 1 month", "2-3m": "In 2–3 months", "exploring": "Just exploring"}
SALARY_PERIODS = {"monthly": "per month", "yearly": "per year"}
COUNTRIES = ["Saudi Arabia", "United Arab Emirates", "Qatar", "Kuwait", "Bahrain", "Oman", "Egypt", "Jordan",
             "Morocco", "Tunisia", "United Kingdom", "Germany", "Netherlands", "Ireland", "Canada", "United States",
             "Australia", "Malaysia", "Singapore", "Turkey", "Other"]
CURRENCIES = ["SAR", "AED", "QAR", "KWD", "BHD", "OMR", "EGP", "JOD", "USD", "EUR", "GBP", "CAD", "AUD", "MYR", "SGD", "TRY"]

# Role families for analytics — first match wins (ordered from specific to general)
ROLE_FAMILIES = [
    ("Cybersecurity", r"secur|soc\b|siem|penetration|pentest|grc|cyber"),
    ("Data & AI", r"\bdata\b|machine learning|\bml\b|\bai\b|analytics|\bbi\b|scientist|business intelligence"),
    ("DevOps & Cloud", r"devops|\bsre\b|cloud|platform engineer|kubernetes|site reliability"),
    ("Ports & Logistics Tech", r"\btos\b|navis|terminal|\bports?\b|logistic|supply chain|warehouse"),
    ("ERP & Business Apps", r"\bsap\b|\berp\b|dynamics|oracle (apps|ebs|fusion)|salesforce|\bcrm\b|odoo"),
    ("QA & Testing", r"\bqa\b|quality assurance|test(er|ing)|sdet"),
    ("UI/UX & Design", r"\bui\b|\bux\b|ui/ux|designer|product design"),
    ("Project & Product Mgmt", r"project manager|program manager|\bpmo\b|product (manager|owner)|scrum master|delivery manager"),
    ("IT Operations & Infrastructure", r"it operations|operations manager|network|infrastructure|system(s)? (admin|engineer)|sysadmin|data ?center|vmware|windows|linux"),
    ("IT Support", r"support|help ?desk|service desk|technician|desktop"),
    ("IT Leadership", r"\bcio\b|\bcto\b|head of|director|it manager|vp\b|vice president|chief"),
    ("Software Development", r"develop|engineer|programmer|software|full ?stack|front ?end|back ?end|\.net|java|python|mobile"),
]

# Approximate USD value of 1 unit of each currency. Gulf currencies are pegged; update the others now and then
# (config.yaml -> fx_to_usd overrides these).
FX_TO_USD = {"USD": 1.0, "SAR": 0.2667, "AED": 0.2723, "QAR": 0.2747, "KWD": 3.25, "BHD": 2.6596, "OMR": 2.6008,
             "JOD": 1.4104, "EGP": 0.0205, "EUR": 1.08, "GBP": 1.27, "CAD": 0.73, "AUD": 0.65, "MYR": 0.22,
             "SGD": 0.74, "TRY": 0.029}


def options() -> dict:
    return {"work_modes": WORK_MODES, "employment": EMPLOYMENT, "levels": LEVELS, "availability": AVAILABILITY,
            "salary_periods": SALARY_PERIODS, "countries": COUNTRIES, "currencies": CURRENCIES}


def role_family(title: str) -> str:
    t = (title or "").lower()
    for fam, rx in ROLE_FAMILIES:
        if re.search(rx, t):
            return fam
    return "Other"


def to_usd_monthly(amount, currency: str, period: str) -> float | None:
    try:
        amount = float(amount)
    except (TypeError, ValueError):
        return None
    if amount <= 0:
        return None
    fx = {**FX_TO_USD, **(load_config().get("fx_to_usd") or {})}
    rate = fx.get((currency or "").upper())
    if rate is None:
        return None
    monthly = amount / 12 if period == "yearly" else amount
    usd = monthly * rate
    return round(usd, 2) if 50 <= usd <= 200_000 else None  # ignore obvious typos


def clean(answers: dict) -> dict:
    """Validate + normalise questionnaire answers. Raises ValueError with a user-facing message."""
    def pick(key, allowed, multi=True):
        v = answers.get(key) or ([] if multi else "")
        if multi:
            v = [x for x in (v if isinstance(v, list) else [v]) if x in allowed]
            return list(dict.fromkeys(v))
        return v if v in allowed else ""

    titles = [t.strip()[:80] for t in (answers.get("desired_titles") or []) if isinstance(t, str) and t.strip()][:5]
    out = {
        "work_modes": pick("work_modes", WORK_MODES),
        "employment_types": pick("employment_types", EMPLOYMENT),
        "target_countries": pick("target_countries", COUNTRIES)[:8],
        "current_country": pick("current_country", COUNTRIES, multi=False),
        "desired_titles": titles,
        "level": pick("level", LEVELS, multi=False),
        "availability": pick("availability", AVAILABILITY, multi=False),
        "relocate": answers.get("relocate") if answers.get("relocate") in ("yes", "no", "maybe") else "",
        "salary_currency": pick("salary_currency", CURRENCIES, multi=False),
        "salary_period": pick("salary_period", SALARY_PERIODS, multi=False) or "monthly",
        "salary_amount": None,
    }
    if answers.get("salary_amount") not in (None, ""):
        try:
            out["salary_amount"] = float(answers["salary_amount"])
        except (TypeError, ValueError):
            raise ValueError("Expected salary must be a number")
        if not out["salary_currency"]:
            raise ValueError("Choose the salary currency")
    if not out["work_modes"]:
        raise ValueError("Choose at least one work type (remote, hybrid or on-site)")
    if not out["desired_titles"]:
        raise ValueError("Tell us at least one job title you want")
    if not out["target_countries"] and "remote" not in out["work_modes"]:
        raise ValueError("Choose at least one country (or select Remote)")
    out["role_family"] = role_family(out["desired_titles"][0])
    out["salary_usd_month"] = to_usd_monthly(out["salary_amount"], out["salary_currency"], out["salary_period"])
    return out
