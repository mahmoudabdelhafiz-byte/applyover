"""Plans and entitlements (Free / Pro). Limits live in config.yaml -> plans."""
from __future__ import annotations

from datetime import datetime, timezone

from . import db
from .settings import load_config

ACTIVE = {"active", "trialing", "past_due"}  # past_due: keep access while the provider retries the card


def plans() -> dict:
    return load_config()["plans"]


def _future(iso: str | None) -> bool:
    if not iso:
        return False
    try:
        t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        return t > datetime.now(timezone.utc)
    except ValueError:
        return False


def plan_of(user: dict | None) -> str:
    if not user:
        return "free"
    if user.get("role") == "admin":
        return "pro"
    s = db.get_subscription(user["id"])
    if not s or s.get("plan") not in plans():
        return "free"
    if s["status"] in ACTIVE:
        return s["plan"]
    # canceled / manual grant: access until the paid period ends
    if s["status"] in ("canceled", "granted") and _future(s.get("current_period_end")):
        return s["plan"]
    return "free"


def limits_for(user: dict | None) -> dict:
    p = plans()
    lim = dict(p.get(plan_of(user), p["free"])["limits"])
    if user and user.get("llm_key_enc"):  # their own AI key: AI limits as on Pro, it's their quota
        pro = p.get("pro", {}).get("limits", {})
        for k in ("ai_scores_per_day", "ai_letters_per_month", "ai_letters_per_day", "ai_active_days"):
            lim[k] = max(lim.get(k, 0), pro.get(k, 0))
    return lim


def has_feature(user: dict | None, feature: str) -> bool:
    p = plans()
    return feature in (p.get(plan_of(user), p["free"]).get("features") or [])


def month_key(prefix: str, user_id: int) -> str:
    return f"{prefix}:{user_id}:{datetime.now(timezone.utc):%Y-%m}"


def day_key(prefix: str, user_id: int) -> str:
    return f"{prefix}:{user_id}:{db.today()}"


def letter_allowance(user: dict) -> tuple[bool, str]:
    """(may use AI for a letter now, reason if not). Checks the daily and the monthly allowance."""
    lim = limits_for(user)
    if int(db.kv_get(day_key("letters_d", user["id"]), "0") or 0) >= lim.get("ai_letters_per_day", 10**6):
        return False, "day"
    if int(db.kv_get(month_key("letters", user["id"]), "0") or 0) >= lim["ai_letters_per_month"]:
        return False, "month"
    return True, ""


def count_letter(user: dict) -> None:
    for k in (month_key("letters", user["id"]), day_key("letters_d", user["id"])):
        db.kv_set(k, str(int(db.kv_get(k, "0") or 0) + 1))


def summary(user: dict) -> dict:
    s = db.get_subscription(user["id"]) or {}
    name = plan_of(user)
    lim = limits_for(user)
    used_letters = int(db.kv_get(month_key("letters", user["id"]), "0") or 0)
    return {"plan": name, "plan_name": plans()[name]["name"], "limits": lim, "features": plans()[name].get("features", []),
            "status": s.get("status"), "provider": s.get("provider"), "period_end": s.get("current_period_end"),
            "cancel_at_period_end": bool(s.get("cancel_at_period_end")), "letters_used_this_month": used_letters,
            "letters_used_today": int(db.kv_get(day_key("letters_d", user["id"]), "0") or 0),
            "applied_today": db.applied_today(user["id"])}
