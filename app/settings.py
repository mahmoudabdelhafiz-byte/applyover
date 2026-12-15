"""Loads settings from .env (secrets) and config.yaml (preferences)."""
from __future__ import annotations

import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = Path(os.getenv("DATA_DIR", str(ROOT / "data")))
for sub in ("", "cv", "screenshots", "ads"):
    (DATA_DIR / sub).mkdir(parents=True, exist_ok=True)

DEFAULT_CONFIG = {
    "search": {
        "default_locations": ["Saudi Arabia", "United Arab Emirates", "Egypt", "Remote"],
        "exclude_keywords": ["intern", "internship", "trainee"],
        "min_score": 60,
        "max_jobs_per_source": 40,
        "max_keywords_per_run": 30,
        "prefilter_score": 25,         # jobs below this keyword score are never shown to a user
        "job_max_age_days": 21,
        "active_user_days": 30,        # only search for users who logged in recently
    },
    "limits": {
        "ai_calls_per_user_per_day": 25,  # shared free AI key; users can add their own key to go unlimited
        "ai_calls_global_per_day": 1000,  # hard safety cap for the shared key across ALL users
        "ai_score_min_keyword": 40,       # keyword score needed before spending an AI call on a job
        "cv_uploads_per_day": 5,
        "score_batch_per_user": 15,       # per cron run, so every user gets a fair share
    },
    "sources": {
        "remotive": True, "remoteok": True, "arbeitnow": True, "jobicy": True,
        "adzuna": False, "jooble": False,
        "greenhouse": True, "lever": True, "ashby": True, "workable": True,
        "linkedin": False,
    },
    "target_companies": {"greenhouse": [], "lever": [], "ashby": [], "workable": []},
    "adzuna_countries": ["gb", "us"],
    "apply": {"auto_submit_known_ats": True},
    "plans": {
        "free": {"name": "Free", "limits": {"ai_scores_per_day": 3, "ai_letters_per_month": 10, "ai_letters_per_day": 3,
                                                   "applications_per_day": 5, "ai_calls_per_day": 8, "ai_active_days": 3},
                 "features": []},
        "pro": {"name": "Pro", "limits": {"ai_scores_per_day": 10, "ai_letters_per_month": 300, "ai_letters_per_day": 30,
                                                 "applications_per_day": 20, "ai_calls_per_day": 60, "ai_active_days": 14},
                "features": ["interview_prep", "salary_insights_full", "priority_refresh"]},
    },
    "billing": {"provider": "paddle", "prices": {}},
    "ai_batch": {"enabled": True, "max_requests": 1500, "max_wait_hours": 30},
    "extension": {"chrome_store_url": "", "edge_store_url": "", "ids": []},
    "analytics": {"min_group_size": 5},
    "leads": {"days": 60, "excluded_sources": [], "target_regions": ["gulf", "europe"]},
    "fx_to_usd": {},
    "consent_version": "2026-12-14.2",
}


def _deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config() -> dict:
    path = ROOT / "config.yaml"
    user_cfg = {}
    if path.exists():
        user_cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return _deep_merge(DEFAULT_CONFIG, user_cfg)


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


DB_PATH = Path(env("DB_PATH", str(DATA_DIR / "applyover.db")))
