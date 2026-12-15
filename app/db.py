"""SQLite storage (WAL mode) for the multi-user service.

jobs     = one shared pool of vacancies, fetched once for everyone
matches  = a user's view of a job: score, letter, status
"""
from __future__ import annotations

import json
import random
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import settings
from .security import decrypt_str, encrypt_str, sha

_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT UNIQUE NOT NULL,
    pw_hash TEXT NOT NULL,
    display_name TEXT,
    role TEXT NOT NULL DEFAULT 'user',          -- user | admin
    verified INTEGER NOT NULL DEFAULT 0,
    ext_token_hash TEXT,
    llm_provider TEXT, llm_key_enc TEXT,         -- optional: user's own free AI key (encrypted)
    country TEXT,
    created_at TEXT, last_login TEXT, disabled INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, created_at TEXT, expires_at TEXT
);
CREATE TABLE IF NOT EXISTS profiles (
    user_id INTEGER PRIMARY KEY,
    data TEXT NOT NULL DEFAULT '{}',
    cv_path TEXT, cv_name TEXT, cv_text_enc TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS consents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL, purpose TEXT NOT NULL, granted INTEGER NOT NULL,
    version TEXT, ip TEXT, user_agent TEXT, created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_consents_user ON consents(user_id, purpose, id);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL, external_id TEXT NOT NULL, fingerprint TEXT,
    title TEXT, company TEXT, location TEXT,
    url TEXT, apply_url TEXT, apply_type TEXT, apply_email TEXT,
    description TEXT, salary TEXT, remote INTEGER DEFAULT 0, posted_at TEXT,
    added_by INTEGER,                              -- user id if saved from the extension
    created_at TEXT,
    UNIQUE(source, external_id)
);
CREATE INDEX IF NOT EXISTS idx_jobs_fp ON jobs(fingerprint);
CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at);
CREATE TABLE IF NOT EXISTS matches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL, job_id INTEGER NOT NULL,
    keyword_score REAL, score REAL, score_reasons TEXT, missing_skills TEXT,
    status TEXT DEFAULT 'new', cover_letter TEXT, error TEXT,
    created_at TEXT, updated_at TEXT, applied_at TEXT,
    UNIQUE(user_id, job_id)
);
CREATE INDEX IF NOT EXISTS idx_matches_user ON matches(user_id, status);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, kind TEXT,
    started_at TEXT, finished_at TEXT, status TEXT, summary TEXT
);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS feature_interest (
    user_id INTEGER NOT NULL, feature TEXT NOT NULL, answer INTEGER NOT NULL, updated_at TEXT,
    PRIMARY KEY (user_id, feature)
);
CREATE TABLE IF NOT EXISTS ai_batches (
    name TEXT PRIMARY KEY, provider TEXT, model TEXT, created_at TEXT, finished_at TEXT,
    state TEXT, requests INTEGER, ok INTEGER DEFAULT 0, failed INTEGER DEFAULT 0, keys TEXT
);
CREATE TABLE IF NOT EXISTS ai_usage (user_id INTEGER, day TEXT, calls INTEGER, PRIMARY KEY(user_id, day));
CREATE TABLE IF NOT EXISTS ads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product TEXT, title TEXT NOT NULL, body TEXT, image TEXT, link_url TEXT NOT NULL, cta TEXT,
    placement TEXT NOT NULL DEFAULT 'dashboard_banner',
    audience TEXT NOT NULL DEFAULT 'all',          -- all | talent_pool | marketing
    active INTEGER NOT NULL DEFAULT 1, weight INTEGER NOT NULL DEFAULT 1,
    starts_at TEXT, ends_at TEXT,
    impressions INTEGER DEFAULT 0, clicks INTEGER DEFAULT 0,
    created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS talent_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, admin_id INTEGER,
    status TEXT, note TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, admin_id INTEGER, action TEXT, target_user INTEGER,
    detail TEXT, ip TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS preferences (
    user_id INTEGER PRIMARY KEY,
    work_modes TEXT, employment_types TEXT, target_countries TEXT, current_country TEXT,
    desired_titles TEXT, role_family TEXT, level TEXT, availability TEXT, relocate TEXT,
    salary_amount REAL, salary_currency TEXT, salary_period TEXT, salary_usd_month REAL,
    created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS leads (
    company_key TEXT PRIMARY KEY, company TEXT, status TEXT DEFAULT 'new', owner_id INTEGER,
    website TEXT, contact_channel TEXT, next_action TEXT, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS lead_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, company_key TEXT, admin_id INTEGER, status TEXT, note TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS subscriptions (
    user_id INTEGER PRIMARY KEY,
    provider TEXT, plan TEXT, status TEXT, price_key TEXT,
    provider_customer_id TEXT, provider_subscription_id TEXT,
    current_period_end TEXT, cancel_at_period_end INTEGER DEFAULT 0,
    granted_by INTEGER, note TEXT, created_at TEXT, updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_subs_provider ON subscriptions(provider_subscription_id);
CREATE TABLE IF NOT EXISTS billing_events (
    event_id TEXT PRIMARY KEY, provider TEXT, event_type TEXT, user_id INTEGER,
    amount_minor INTEGER, currency TEXT, received_at TEXT
);
CREATE TABLE IF NOT EXISTS deletions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, email_hash TEXT, deleted_at TEXT
);
"""

STATUSES = ["new", "low_match", "ready", "approved", "applying", "applied", "needs_you", "failed", "rejected"]
PURPOSES = ["service", "talent_pool", "marketing"]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(settings.DB_PATH, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def tx():
    with _lock:
        conn = _connect()
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()


MIGRATIONS = [
    ("jobs", "skills", "TEXT"),            # skills extracted once per job (no AI), shared by all users
    ("jobs", "last_seen", "TEXT"),         # last time a search still found this posting (= still open)
    ("jobs", "reposts", "INTEGER DEFAULT 0"),  # same title+company re-published under a new id
    ("users", "last_active", "TEXT"),
    ("matches", "ai_pending", "INTEGER DEFAULT 0"),  # waiting for the nightly batch AI score       # last time the user opened the app (updated at most hourly)
]


def init_db() -> None:
    with tx() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript(SCHEMA)
        for table, col, typ in MIGRATIONS:
            cols = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
            if col not in cols:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")


def _j(v):
    return v if isinstance(v, str) or v is None else json.dumps(v, ensure_ascii=False)


def _jl(v):
    try:
        return json.loads(v) if v else []
    except (TypeError, json.JSONDecodeError):
        return [v]


# ================================================================== users & sessions
def create_user(email: str, pw_hash: str, display_name: str = "", role: str = "user",
                verified: bool = False, country: str = "") -> int:
    with tx() as c:
        return c.execute(
            "INSERT INTO users(email, pw_hash, display_name, role, verified, country, created_at) VALUES (?,?,?,?,?,?,?)",
            (email.lower().strip(), pw_hash, display_name, role, int(verified), country, now())).lastrowid


def get_user(user_id: int) -> dict | None:
    with tx() as c:
        r = c.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    return dict(r) if r else None


def get_user_by_email(email: str) -> dict | None:
    with tx() as c:
        r = c.execute("SELECT * FROM users WHERE email=?", (email.lower().strip(),)).fetchone()
    return dict(r) if r else None


def get_user_by_ext_token(token: str) -> dict | None:
    if not token:
        return None
    with tx() as c:
        r = c.execute("SELECT * FROM users WHERE ext_token_hash=? AND disabled=0", (sha(token),)).fetchone()
    return dict(r) if r else None


def update_user(user_id: int, **fields) -> None:
    if fields:
        with tx() as c:
            c.execute(f"UPDATE users SET {', '.join(f'{k}=?' for k in fields)} WHERE id=?", [*fields.values(), user_id])


def list_users(q: str = "", limit: int = 200, offset: int = 0) -> list[dict]:
    sql = """SELECT u.id, u.email, u.display_name, u.role, u.verified, u.country, u.created_at, u.last_login, u.disabled,
             (SELECT COUNT(*) FROM matches m WHERE m.user_id=u.id AND m.status='applied') applied
             FROM users u"""
    args: list = []
    if q:
        sql += " WHERE u.email LIKE ? OR u.display_name LIKE ?"
        args += [f"%{q}%"] * 2
    sql += " ORDER BY u.id DESC LIMIT ? OFFSET ?"
    with tx() as c:
        rows = [dict(r) for r in c.execute(sql, args + [limit, offset]).fetchall()]
    for r in rows:
        r["consents"] = current_consents(r["id"])
    return rows


def active_user_ids(days: int) -> list[int]:
    with tx() as c:
        return [r["id"] for r in c.execute(
            """SELECT u.id FROM users u JOIN profiles p ON p.user_id=u.id
               WHERE u.disabled=0 AND p.cv_path IS NOT NULL
               AND replace(substr(COALESCE(u.last_active, u.last_login, u.created_at),1,19),'T',' ') >= datetime('now', ?)""",
            (f"-{days} days",)).fetchall()]


def delete_user(user_id: int) -> None:
    """Right to erasure: removes the account, profile, CV file, matches, sessions, notes and consent log.
    Keeps only a hash of the email + date as proof the deletion happened."""
    u = get_user(user_id)
    if not u:
        return
    prof = get_profile(user_id)
    if prof.get("cv_path"):
        Path(prof["cv_path"]).unlink(missing_ok=True)
    for shot in (settings.DATA_DIR / "screenshots").glob(f"u{user_id}_*.png"):
        shot.unlink(missing_ok=True)
    with tx() as c:
        for t in ("sessions", "profiles", "consents", "matches", "ai_usage", "talent_notes", "preferences", "subscriptions",
                  "feature_interest"):
            c.execute(f"DELETE FROM {t} WHERE user_id=?", (user_id,))
        c.execute("UPDATE jobs SET added_by=NULL WHERE added_by=?", (user_id,))
        c.execute("DELETE FROM users WHERE id=?", (user_id,))
        c.execute("INSERT INTO deletions(email_hash, deleted_at) VALUES (?,?)", (sha(u["email"]), now()))


def create_session(user_id: int, token: str, days: int = 30) -> None:
    with tx() as c:
        c.execute("INSERT INTO sessions VALUES (?,?,?, datetime('now', ?))", (sha(token), user_id, now(), f"+{days} days"))
        c.execute("UPDATE users SET last_login=? WHERE id=?", (now(), user_id))
        c.execute("DELETE FROM sessions WHERE expires_at < datetime('now')")


def session_user(token: str | None) -> dict | None:
    if not token:
        return None
    with tx() as c:
        r = c.execute("""SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id
                         WHERE s.token_hash=? AND s.expires_at > datetime('now') AND u.disabled=0""",
                      (sha(token),)).fetchone()
    return dict(r) if r else None


def touch_active(user: dict) -> None:
    """Remember that the user used the app. Written at most once an hour per user."""
    last = (user.get("last_active") or "")[:13]
    if last == now()[:13]:
        return
    with tx() as c:
        c.execute("UPDATE users SET last_active=? WHERE id=?", (now(), user["id"]))


def active_within(user: dict, days: int) -> bool:
    ts = (user.get("last_active") or user.get("last_login") or user.get("created_at") or "")[:19].replace("T", " ")
    if not ts:
        return False
    with tx() as c:
        return bool(c.execute("SELECT ? >= datetime('now', ?)", (ts, f"-{days} days")).fetchone()[0])


def delete_session(token: str) -> None:
    with tx() as c:
        c.execute("DELETE FROM sessions WHERE token_hash=?", (sha(token),))


def delete_user_sessions(user_id: int) -> None:
    with tx() as c:
        c.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))


# ================================================================== profiles (CV text encrypted)
def get_profile(user_id: int) -> dict:
    with tx() as c:
        r = c.execute("SELECT * FROM profiles WHERE user_id=?", (user_id,)).fetchone()
    if not r:
        return {"data": {}, "cv_path": None, "cv_name": None, "cv_text": ""}
    return {"data": json.loads(r["data"] or "{}"), "cv_path": r["cv_path"], "cv_name": r["cv_name"],
            "cv_text": decrypt_str(r["cv_text_enc"]), "updated_at": r["updated_at"]}


def save_profile(user_id: int, data: dict, cv_path: str | None = None, cv_name: str | None = None,
                 cv_text: str | None = None) -> None:
    cur = get_profile(user_id)
    with tx() as c:
        c.execute("""INSERT INTO profiles(user_id, data, cv_path, cv_name, cv_text_enc, updated_at) VALUES (?,?,?,?,?,?)
                     ON CONFLICT(user_id) DO UPDATE SET data=excluded.data, cv_path=excluded.cv_path,
                     cv_name=excluded.cv_name, cv_text_enc=excluded.cv_text_enc, updated_at=excluded.updated_at""",
                  (user_id, json.dumps(data, ensure_ascii=False),
                   cv_path if cv_path is not None else cur["cv_path"],
                   cv_name if cv_name is not None else cur["cv_name"],
                   encrypt_str(cv_text if cv_text is not None else cur["cv_text"]), now()))


# ================================================================== job-preferences questionnaire
PREF_LISTS = ("work_modes", "employment_types", "target_countries", "desired_titles")
PREF_FIELDS = ("work_modes", "employment_types", "target_countries", "current_country", "desired_titles", "role_family",
               "level", "availability", "relocate", "salary_amount", "salary_currency", "salary_period", "salary_usd_month")


def save_preferences(user_id: int, p: dict) -> None:
    vals = [json.dumps(p.get(k) or []) if k in PREF_LISTS else p.get(k) for k in PREF_FIELDS]
    with tx() as c:
        c.execute(f"""INSERT INTO preferences(user_id, {','.join(PREF_FIELDS)}, created_at, updated_at)
                      VALUES (?, {','.join('?' * len(PREF_FIELDS))}, ?, ?)
                      ON CONFLICT(user_id) DO UPDATE SET {', '.join(f'{k}=excluded.{k}' for k in PREF_FIELDS)},
                      updated_at=excluded.updated_at""", [user_id, *vals, now(), now()])


def _pref_row(r) -> dict:
    d = dict(r)
    for k in PREF_LISTS:
        d[k] = json.loads(d.get(k) or "[]")
    return d


def get_preferences(user_id: int) -> dict | None:
    with tx() as c:
        r = c.execute("SELECT * FROM preferences WHERE user_id=?", (user_id,)).fetchone()
    return _pref_row(r) if r else None


def all_preferences(since_days: int | None = None) -> list[dict]:
    """Rows for internal analytics (joined with account country / experience). Never shown row-by-row."""
    sql = """SELECT p.*, u.created_at AS joined_at, u.country AS account_country FROM preferences p
             JOIN users u ON u.id=p.user_id WHERE u.disabled=0"""
    args: list = []
    if since_days:
        sql += " AND replace(substr(p.updated_at,1,19),'T',' ') >= datetime('now', ?)"
        args.append(f"-{since_days} days")
    with tx() as c:
        rows = [_pref_row(r) for r in c.execute(sql, args)]
    for r in rows:
        prof = get_profile(r["user_id"])["data"]
        r["years_experience"] = prof.get("years_experience")
    return rows


# ================================================================== subscriptions / billing
SUB_FIELDS = ("provider", "plan", "status", "price_key", "provider_customer_id", "provider_subscription_id",
              "current_period_end", "cancel_at_period_end", "granted_by", "note")


def get_subscription(user_id: int) -> dict | None:
    with tx() as c:
        r = c.execute("SELECT * FROM subscriptions WHERE user_id=?", (user_id,)).fetchone()
    return dict(r) if r else None


def save_subscription(user_id: int, **fields) -> None:
    fields = {k: v for k, v in fields.items() if k in SUB_FIELDS}
    with tx() as c:
        if c.execute("SELECT 1 FROM subscriptions WHERE user_id=?", (user_id,)).fetchone():
            fields["updated_at"] = now()
            c.execute(f"UPDATE subscriptions SET {', '.join(f'{k}=?' for k in fields)} WHERE user_id=?", [*fields.values(), user_id])
        else:
            fields.update(user_id=user_id, created_at=now(), updated_at=now())
            c.execute(f"INSERT INTO subscriptions({','.join(fields)}) VALUES ({','.join('?' * len(fields))})", list(fields.values()))


def user_by_provider_ids(subscription_id: str | None = None, customer_id: str | None = None) -> int | None:
    with tx() as c:
        if subscription_id:
            r = c.execute("SELECT user_id FROM subscriptions WHERE provider_subscription_id=?", (subscription_id,)).fetchone()
            if r:
                return r["user_id"]
        if customer_id:
            r = c.execute("SELECT user_id FROM subscriptions WHERE provider_customer_id=?", (customer_id,)).fetchone()
            if r:
                return r["user_id"]
    return None


def record_billing_event(event_id: str, provider: str, event_type: str, user_id: int | None,
                         amount_minor: int | None = None, currency: str | None = None) -> bool:
    """Returns False if this event was already processed (webhooks can be delivered more than once)."""
    with tx() as c:
        try:
            c.execute("INSERT INTO billing_events VALUES (?,?,?,?,?,?,?)",
                      (event_id, provider, event_type, user_id, amount_minor, currency, now()))
            return True
        except sqlite3.IntegrityError:
            return False


def billing_overview() -> dict:
    with tx() as c:
        subs = [dict(r) for r in c.execute(
            """SELECT s.*, u.email FROM subscriptions s LEFT JOIN users u ON u.id=s.user_id ORDER BY s.updated_at DESC""")]
        revenue = [dict(r) for r in c.execute(
            """SELECT currency, substr(received_at,1,7) month, SUM(amount_minor) amount_minor, COUNT(*) payments
               FROM billing_events WHERE event_type='transaction.completed' AND amount_minor IS NOT NULL
               GROUP BY currency, month ORDER BY month DESC LIMIT 24""")]
        users = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    return {"subscriptions": subs, "revenue": revenue, "users": users}


# ================================================================== consents (append-only log)
def record_consent(user_id: int, purpose: str, granted: bool, version: str, ip: str = "", ua: str = "") -> None:
    if purpose not in PURPOSES:
        raise ValueError(purpose)
    with tx() as c:
        c.execute("INSERT INTO consents(user_id, purpose, granted, version, ip, user_agent, created_at) VALUES (?,?,?,?,?,?,?)",
                  (user_id, purpose, int(granted), version, ip, (ua or "")[:250], now()))


def current_consents(user_id: int) -> dict:
    out = {p: False for p in PURPOSES}
    with tx() as c:
        for r in c.execute("""SELECT purpose, granted FROM consents WHERE id IN
                              (SELECT MAX(id) FROM consents WHERE user_id=? GROUP BY purpose)""", (user_id,)):
            out[r["purpose"]] = bool(r["granted"])
    return out


def consent_history(user_id: int) -> list[dict]:
    with tx() as c:
        return [dict(r) for r in c.execute(
            "SELECT purpose, granted, version, created_at FROM consents WHERE user_id=? ORDER BY id", (user_id,))]


def users_with_consent(purpose: str) -> list[int]:
    with tx() as c:
        return [r["user_id"] for r in c.execute(
            """SELECT c.user_id FROM consents c JOIN users u ON u.id=c.user_id
               WHERE c.id IN (SELECT MAX(id) FROM consents WHERE purpose=? GROUP BY user_id)
               AND c.granted=1 AND u.disabled=0""", (purpose,))]


# ================================================================== jobs (shared pool)
JOB_FIELDS = ["source", "external_id", "fingerprint", "title", "company", "location", "url", "apply_url",
              "apply_type", "apply_email", "description", "salary", "remote", "posted_at", "added_by"]


def upsert_job(job: dict) -> tuple[int, bool]:
    with tx() as c:
        r = c.execute("SELECT id FROM jobs WHERE source=? AND external_id=?", (job["source"], job["external_id"])).fetchone()
        if r:  # still published -> still open
            c.execute("UPDATE jobs SET last_seen=? WHERE id=?", (now(), r["id"]))
            return r["id"], False
        if job.get("fingerprint"):
            r = c.execute("SELECT id, external_id, source FROM jobs WHERE fingerprint=?", (job["fingerprint"],)).fetchone()
            if r:
                # same role + company under a new id on the same board = re-posted (hard to fill)
                if r["source"] == job["source"] and r["external_id"] != job["external_id"]:
                    c.execute("UPDATE jobs SET reposts=COALESCE(reposts,0)+1, last_seen=? WHERE id=?", (now(), r["id"]))
                else:
                    c.execute("UPDATE jobs SET last_seen=? WHERE id=?", (now(), r["id"]))
                return r["id"], False
        from .skills import extract_skills
        cols = JOB_FIELDS + ["skills", "created_at", "last_seen"]
        vals = [job.get(f) for f in JOB_FIELDS] + [
            json.dumps(extract_skills(f"{job.get('title', '')}\n{job.get('description', '')}")), now(), now()]
        return c.execute(f"INSERT INTO jobs({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals).lastrowid, True


def get_job(job_id: int) -> dict | None:
    with tx() as c:
        r = c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return dict(r) if r else None


def recent_jobs_unmatched(user_id: int, days: int) -> list[dict]:
    with tx() as c:
        return [dict(r) for r in c.execute(
            """SELECT j.* FROM jobs j WHERE replace(substr(j.created_at,1,19),'T',' ') >= datetime('now', ?)
               AND (j.added_by IS NULL OR j.added_by=?)
               AND NOT EXISTS (SELECT 1 FROM matches m WHERE m.user_id=? AND m.job_id=j.id)""",
            (f"-{days} days", user_id, user_id)).fetchall()]


def job_skills_for_user(user_id: int, days: int = 60) -> list[list[str]]:
    """Skill lists of the jobs this user matched recently (their 'market'). Backfills jobs saved before skills existed."""
    from .skills import extract_skills
    out = []
    with tx() as c:
        rows = c.execute("""SELECT j.id, j.title, j.description, j.skills FROM matches m JOIN jobs j ON j.id=m.job_id
                            WHERE m.user_id=? AND m.status != 'rejected'
                            AND replace(substr(m.created_at,1,19),'T',' ') >= datetime('now', ?)""",
                         (user_id, f"-{days} days")).fetchall()
        for r in rows:
            if r["skills"] is None:
                sk = extract_skills(f"{r['title']}\n{r['description']}")
                c.execute("UPDATE jobs SET skills=? WHERE id=?", (json.dumps(sk), r["id"]))
            else:
                sk = json.loads(r["skills"])
            out.append(sk)
    return out


def count_jobs() -> int:
    with tx() as c:
        return c.execute("SELECT COUNT(*) n FROM jobs").fetchone()["n"]


# ================================================================== matches (per user)
M_COLS = """m.id, m.user_id, m.job_id, m.keyword_score, m.score, m.score_reasons, m.missing_skills, m.status,
            m.cover_letter, m.error, m.created_at, m.updated_at, m.applied_at, m.ai_pending,
            j.source, j.title, j.company, j.location, j.url, j.apply_url, j.apply_type, j.apply_email,
            j.description, j.salary, j.remote, j.posted_at"""


def _row(r) -> dict:
    d = dict(r)
    d["score_reasons"] = _jl(d.get("score_reasons"))
    d["missing_skills"] = _jl(d.get("missing_skills"))
    return d


def add_match(user_id: int, job_id: int, keyword_score: float, reasons: list, status: str = "new") -> bool:
    with tx() as c:
        try:
            c.execute("""INSERT INTO matches(user_id, job_id, keyword_score, score_reasons, status, created_at, updated_at)
                         VALUES (?,?,?,?,?,?,?)""", (user_id, job_id, keyword_score, _j(reasons), status, now(), now()))
            return True
        except sqlite3.IntegrityError:
            return False


def update_match(match_id: int, **fields) -> None:
    if not fields:
        return
    fields["updated_at"] = now()
    for k in ("score_reasons", "missing_skills"):
        if k in fields:
            fields[k] = _j(fields[k])
    with tx() as c:
        c.execute(f"UPDATE matches SET {', '.join(f'{k}=?' for k in fields)} WHERE id=?", [*fields.values(), match_id])


def get_match(user_id: int, match_id: int) -> dict | None:
    with tx() as c:
        r = c.execute(f"SELECT {M_COLS} FROM matches m JOIN jobs j ON j.id=m.job_id WHERE m.id=? AND m.user_id=?",
                      (match_id, user_id)).fetchone()
    return _row(r) if r else None


def list_matches(user_id: int, status: str | None = None, q: str | None = None, limit: int = 300) -> list[dict]:
    sql = f"SELECT {M_COLS} FROM matches m JOIN jobs j ON j.id=m.job_id WHERE m.user_id=?"
    args: list = [user_id]
    if status:
        st = status.split(",")
        sql += f" AND m.status IN ({','.join('?' * len(st))})"
        args += st
    if q:
        sql += " AND (j.title LIKE ? OR j.company LIKE ? OR j.location LIKE ?)"
        args += [f"%{q}%"] * 3
    sql += " ORDER BY COALESCE(m.score, m.keyword_score, 0) DESC, m.id DESC LIMIT ?"
    with tx() as c:
        return [_row(r) for r in c.execute(sql, args + [limit]).fetchall()]


def match_stats(user_id: int) -> dict:
    with tx() as c:
        rows = c.execute("SELECT status, COUNT(*) n FROM matches WHERE user_id=? GROUP BY status", (user_id,)).fetchall()
    out = {s: 0 for s in STATUSES}
    out.update({r["status"]: r["n"] for r in rows})
    out["applied_today"] = applied_today(user_id)
    out["total"] = sum(r["n"] for r in rows)
    return out


def applied_today(user_id: int) -> int:
    with tx() as c:
        return c.execute("SELECT COUNT(*) n FROM matches WHERE user_id=? AND status='applied' AND date(applied_at)=date('now')",
                         (user_id,)).fetchone()["n"]


def claim_next(user_id: int, only_types: set | None = None, exclude_types: set | None = None) -> dict | None:
    with tx() as c:
        rows = c.execute(f"""SELECT {M_COLS} FROM matches m JOIN jobs j ON j.id=m.job_id
                             WHERE m.user_id=? AND m.status='approved'
                             ORDER BY COALESCE(m.score, m.keyword_score, 0) DESC, m.id""", (user_id,)).fetchall()
        for r in rows:
            if only_types and r["apply_type"] not in only_types:
                continue
            if exclude_types and r["apply_type"] in exclude_types:
                continue
            c.execute("UPDATE matches SET status='applying', error=NULL, updated_at=? WHERE id=?", (now(), r["id"]))
            return _row(r)
    return None


def release_stuck(minutes: int = 30) -> None:
    with tx() as c:
        c.execute("""UPDATE matches SET status='approved' WHERE status='applying'
                     AND replace(substr(updated_at,1,19),'T',' ') < datetime('now', ?)""", (f"-{minutes} minutes",))


def users_with_status(status: str, apply_type: str | None = None) -> list[int]:
    sql = "SELECT DISTINCT m.user_id FROM matches m JOIN jobs j ON j.id=m.job_id WHERE m.status=?"
    args = [status]
    if apply_type:
        sql += " AND j.apply_type=?"
        args.append(apply_type)
    with tx() as c:
        return [r["user_id"] for r in c.execute(sql, args)]


# ================================================================== AI usage quota
def ai_calls_today(user_id: int) -> int:
    with tx() as c:
        r = c.execute("SELECT calls FROM ai_usage WHERE user_id=? AND day=?", (user_id, today())).fetchone()
    return r["calls"] if r else 0


def ai_incr(user_id: int, n: int = 1) -> None:
    with tx() as c:
        c.execute("""INSERT INTO ai_usage(user_id, day, calls) VALUES (?,?,?)
                     ON CONFLICT(user_id, day) DO UPDATE SET calls=calls+excluded.calls""", (user_id, today(), n))


def ai_calls_global_today() -> int:
    with tx() as c:
        return c.execute("SELECT COALESCE(SUM(calls),0) FROM ai_usage WHERE day=?", (today(),)).fetchone()[0]


def ai_top_users_today(limit: int = 10) -> list[dict]:
    with tx() as c:
        return [dict(r) for r in c.execute(
            """SELECT a.user_id, u.email, a.calls FROM ai_usage a LEFT JOIN users u ON u.id=a.user_id
               WHERE a.day=? ORDER BY a.calls DESC LIMIT ?""", (today(), limit))]


def count_own_key_users() -> int:
    with tx() as c:
        return c.execute("SELECT COUNT(*) FROM users WHERE llm_key_enc IS NOT NULL").fetchone()[0]


def ai_daily_history(days: int = 14) -> list[dict]:
    with tx() as c:
        return [dict(r) for r in c.execute(
            "SELECT day, SUM(calls) calls FROM ai_usage GROUP BY day ORDER BY day DESC LIMIT ?", (days,))]


# ================================================================== runs / kv
def start_run(kind: str, user_id: int | None = None) -> int:
    with tx() as c:
        return c.execute("INSERT INTO runs(user_id, kind, started_at, status) VALUES (?,?,?, 'running')",
                         (user_id, kind, now())).lastrowid


def finish_run(run_id: int, status: str, summary) -> None:
    with tx() as c:
        c.execute("UPDATE runs SET finished_at=?, status=?, summary=? WHERE id=?",
                  (now(), status, summary if isinstance(summary, str) else json.dumps(summary, default=str), run_id))


def list_runs(user_id: int | None = None, limit: int = 30) -> list[dict]:
    with tx() as c:
        if user_id is None:
            return [dict(r) for r in c.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,))]
        return [dict(r) for r in c.execute("SELECT * FROM runs WHERE user_id=? ORDER BY id DESC LIMIT ?", (user_id, limit))]


def running(kind: str, user_id: int | None = None) -> bool:
    with tx() as c:
        return bool(c.execute("""SELECT 1 FROM runs WHERE kind=? AND status='running' AND (? IS NULL OR user_id=?)
                                 AND replace(substr(started_at,1,19),'T',' ') > datetime('now','-2 hours')""",
                              (kind, user_id, user_id)).fetchone())


def kv_set(k: str, v: str) -> None:
    with tx() as c:
        c.execute("INSERT INTO kv(k, v) VALUES (?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))


def kv_get(k: str, default: str | None = None) -> str | None:
    with tx() as c:
        r = c.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    return r["v"] if r else default


# ================================================================== ads (Barmageyat promotions)
AD_FIELDS = ["product", "title", "body", "image", "link_url", "cta", "placement", "audience", "active", "weight",
             "starts_at", "ends_at"]
PLACEMENTS = ["dashboard_banner", "job_panel", "sidebar_card", "landing_page", "extension_popup"]


def save_ad(ad: dict, ad_id: int | None = None) -> int:
    vals = {k: ad.get(k) for k in AD_FIELDS if k in ad}
    with tx() as c:
        if ad_id:
            vals["updated_at"] = now()
            c.execute(f"UPDATE ads SET {', '.join(f'{k}=?' for k in vals)} WHERE id=?", [*vals.values(), ad_id])
            return ad_id
        vals["created_at"] = vals["updated_at"] = now()
        return c.execute(f"INSERT INTO ads({','.join(vals)}) VALUES ({','.join('?' * len(vals))})",
                         list(vals.values())).lastrowid


def delete_ad(ad_id: int) -> None:
    with tx() as c:
        c.execute("DELETE FROM ads WHERE id=?", (ad_id,))


def list_ads() -> list[dict]:
    with tx() as c:
        return [dict(r) for r in c.execute("SELECT * FROM ads ORDER BY active DESC, id DESC")]


def get_ad(ad_id: int) -> dict | None:
    with tx() as c:
        r = c.execute("SELECT * FROM ads WHERE id=?", (ad_id,)).fetchone()
    return dict(r) if r else None


def pick_ad(placement: str, consents: dict | None = None) -> dict | None:
    """Weighted random among active ads for this placement and the viewer's audience."""
    consents = consents or {}
    with tx() as c:
        rows = [dict(r) for r in c.execute(
            """SELECT * FROM ads WHERE active=1 AND placement=?
               AND (starts_at IS NULL OR starts_at='' OR starts_at <= date('now'))
               AND (ends_at IS NULL OR ends_at='' OR ends_at >= date('now'))""", (placement,))]
    rows = [r for r in rows if r["audience"] == "all" or consents.get(r["audience"])]
    if not rows:
        return None
    ad = random.choices(rows, weights=[max(1, r["weight"] or 1) for r in rows])[0]
    with tx() as c:
        c.execute("UPDATE ads SET impressions=impressions+1 WHERE id=?", (ad["id"],))
    return ad


def ad_click(ad_id: int) -> dict | None:
    with tx() as c:
        c.execute("UPDATE ads SET clicks=clicks+1 WHERE id=?", (ad_id,))
    return get_ad(ad_id)


# ================================================================== B2B leads (from PUBLIC job listings only)
def public_jobs_for_leads(days: int, excluded_sources: list[str]) -> list[dict]:
    """Jobs fetched from public sources. Jobs saved by users (added_by) are never used: user activity stays private."""
    with tx() as c:
        rows = [dict(r) for r in c.execute(
            """SELECT id, source, title, company, location, url, apply_url, apply_type, salary, remote, posted_at,
                      skills, created_at, last_seen, COALESCE(reposts,0) reposts
               FROM jobs WHERE added_by IS NULL AND company IS NOT NULL AND company != ''
               AND replace(substr(COALESCE(last_seen, created_at),1,19),'T',' ') >= datetime('now', ?)""",
            (f"-{days} days",))]
    ex = {s.lower() for s in excluded_sources}
    return [r for r in rows if r["source"].lower() not in ex and not r["source"].startswith("saved:")]


def get_lead(key: str) -> dict | None:
    with tx() as c:
        r = c.execute("SELECT * FROM leads WHERE company_key=?", (key,)).fetchone()
    return dict(r) if r else None


def all_lead_states() -> dict:
    with tx() as c:
        return {r["company_key"]: dict(r) for r in c.execute("SELECT * FROM leads")}


def save_lead(key: str, company: str, **fields) -> None:
    cur = get_lead(key)
    with tx() as c:
        if not cur:
            c.execute("INSERT INTO leads(company_key, company, created_at, updated_at) VALUES (?,?,?,?)", (key, company, now(), now()))
        if fields:
            fields["updated_at"] = now()
            c.execute(f"UPDATE leads SET {', '.join(f'{k}=?' for k in fields)} WHERE company_key=?", [*fields.values(), key])


def add_lead_note(key: str, admin_id: int, status: str, note: str) -> None:
    with tx() as c:
        c.execute("INSERT INTO lead_notes(company_key, admin_id, status, note, created_at) VALUES (?,?,?,?,?)",
                  (key, admin_id, status, note, now()))


def lead_notes(key: str) -> list[dict]:
    with tx() as c:
        return [dict(r) for r in c.execute(
            """SELECT n.*, a.email admin_email FROM lead_notes n LEFT JOIN users a ON a.id=n.admin_id
               WHERE n.company_key=? ORDER BY n.id DESC""", (key,))]


# ================================================================== talent pool notes & audit
def add_note(user_id: int, admin_id: int, status: str, note: str) -> None:
    with tx() as c:
        c.execute("INSERT INTO talent_notes(user_id, admin_id, status, note, created_at) VALUES (?,?,?,?,?)",
                  (user_id, admin_id, status, note, now()))


def list_notes(user_id: int) -> list[dict]:
    with tx() as c:
        return [dict(r) for r in c.execute(
            """SELECT n.*, a.email admin_email FROM talent_notes n LEFT JOIN users a ON a.id=n.admin_id
               WHERE n.user_id=? ORDER BY n.id DESC""", (user_id,))]


def latest_note_status(user_id: int) -> str | None:
    with tx() as c:
        r = c.execute("SELECT status FROM talent_notes WHERE user_id=? ORDER BY id DESC LIMIT 1", (user_id,)).fetchone()
    return r["status"] if r else None


def audit(admin_id: int, action: str, target_user: int | None = None, detail: str = "", ip: str = "") -> None:
    with tx() as c:
        c.execute("INSERT INTO audit_log(admin_id, action, target_user, detail, ip, created_at) VALUES (?,?,?,?,?,?)",
                  (admin_id, action, target_user, detail[:500], ip, now()))


def list_audit(limit: int = 200) -> list[dict]:
    with tx() as c:
        return [dict(r) for r in c.execute(
            """SELECT l.*, a.email admin_email FROM audit_log l LEFT JOIN users a ON a.id=l.admin_id
               ORDER BY l.id DESC LIMIT ?""", (limit,))]


def overview() -> dict:
    with tx() as c:
        q = lambda sql, *a: c.execute(sql, a).fetchone()[0]  # noqa: E731
        return {
            "users": q("SELECT COUNT(*) FROM users"),
            "users_with_cv": q("SELECT COUNT(*) FROM profiles WHERE cv_path IS NOT NULL"),
            "new_users_7d": q("SELECT COUNT(*) FROM users WHERE replace(substr(created_at,1,19),'T',' ') >= datetime('now','-7 days')"),
            "active_7d": q("SELECT COUNT(*) FROM users WHERE replace(substr(COALESCE(last_login,''),1,19),'T',' ') >= datetime('now','-7 days')"),
            "jobs": q("SELECT COUNT(*) FROM jobs"),
            "applications": q("SELECT COUNT(*) FROM matches WHERE status='applied'"),
            "applications_7d": q("SELECT COUNT(*) FROM matches WHERE status='applied' AND replace(substr(applied_at,1,19),'T',' ') >= datetime('now','-7 days')"),
            "ad_impressions": q("SELECT COALESCE(SUM(impressions),0) FROM ads"),
            "ad_clicks": q("SELECT COALESCE(SUM(clicks),0) FROM ads"),
            "deletions": q("SELECT COUNT(*) FROM deletions"),
        }


# ================================================================== AI batches (nightly scoring at half price)
def save_batch(name: str, provider: str, model: str, keys: dict) -> None:
    with tx() as c:
        c.execute("INSERT INTO ai_batches(name, provider, model, created_at, state, requests, keys) VALUES (?,?,?,?,?,?,?)",
                  (name, provider, model, now(), "submitted", len(keys), json.dumps(keys)))


def open_batches() -> list[dict]:
    with tx() as c:
        rows = c.execute("SELECT * FROM ai_batches WHERE finished_at IS NULL ORDER BY created_at").fetchall()
    return [dict(r) | {"keys": json.loads(r["keys"] or "{}")} for r in rows]


def finish_batch(name: str, state: str, ok: int, failed: int) -> None:
    with tx() as c:
        c.execute("UPDATE ai_batches SET finished_at=?, state=?, ok=?, failed=?, keys=NULL WHERE name=?",
                  (now(), state, ok, failed, name))


def set_batch_state(name: str, state: str) -> None:
    with tx() as c:
        c.execute("UPDATE ai_batches SET state=? WHERE name=?", (state, name))


def recent_batches(limit: int = 10) -> list[dict]:
    with tx() as c:
        return [dict(r) for r in c.execute(
            "SELECT name, model, created_at, finished_at, state, requests, ok, failed FROM ai_batches ORDER BY created_at DESC LIMIT ?",
            (limit,))]


def clear_ai_pending(match_ids: list[int]) -> None:
    if not match_ids:
        return
    with tx() as c:
        c.executemany("UPDATE matches SET ai_pending=0 WHERE id=?", [(i,) for i in match_ids])


# ================================================================== interest in features we may build next
INTEREST_FEATURES = {"cv_review"}


def set_interest(user_id: int, feature: str, answer: bool) -> None:
    with tx() as c:
        c.execute("""INSERT INTO feature_interest(user_id, feature, answer, updated_at) VALUES (?,?,?,?)
                     ON CONFLICT(user_id, feature) DO UPDATE SET answer=excluded.answer, updated_at=excluded.updated_at""",
                  (user_id, feature, int(bool(answer)), now()))


def get_interest(user_id: int) -> dict:
    with tx() as c:
        return {r["feature"]: bool(r["answer"]) for r in
                c.execute("SELECT feature, answer FROM feature_interest WHERE user_id=?", (user_id,))}


def interest_summary(feature: str) -> dict:
    """Counts only — no list of people. Talent-pool overlap uses current consents."""
    with tx() as c:
        yes, no = c.execute("SELECT COALESCE(SUM(answer=1),0), COALESCE(SUM(answer=0),0) FROM feature_interest WHERE feature=?",
                            (feature,)).fetchone()
        active = c.execute("""SELECT COUNT(*) FROM users WHERE replace(substr(COALESCE(last_active, last_login, created_at),1,19),'T',' ')
                              >= datetime('now','-30 days')""").fetchone()[0]
        yes_30 = c.execute("""SELECT COUNT(*) FROM feature_interest WHERE feature=? AND answer=1
                              AND replace(substr(updated_at,1,19),'T',' ') >= datetime('now','-30 days')""", (feature,)).fetchone()[0]
    pool = set(users_with_consent("talent_pool"))
    with tx() as c:
        yes_ids = [r[0] for r in c.execute("SELECT user_id FROM feature_interest WHERE feature=? AND answer=1", (feature,))]
    return {"feature": feature, "yes": yes, "no": no, "yes_last_30_days": yes_30, "active_users_30_days": active,
            "yes_in_talent_pool": sum(1 for i in yes_ids if i in pool)}
