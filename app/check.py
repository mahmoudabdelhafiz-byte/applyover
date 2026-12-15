"""`python cli.py check` — run once after uploading to a new host (shared hosting or VPS).

Prints OK / WARN / FAIL for everything the app needs, without changing anything.
"""
from __future__ import annotations

import os
import smtplib
import sqlite3
import ssl
import sys

import httpx

from . import settings
from .settings import env

RESULTS: list[tuple[str, str, str]] = []


def _add(level: str, what: str, detail: str = "") -> None:
    RESULTS.append((level, what, detail))


def _err(r) -> str:
    """Short error text from an API response (never includes the key)."""
    try:
        j = r.json()
        j = j[0] if isinstance(j, list) and j else j
        e = j.get("error") if isinstance(j, dict) else None
        msg = (e.get("message") if isinstance(e, dict) else e) or r.text
    except Exception:  # noqa: BLE001
        msg = r.text
    key = env("LLM_API_KEY")
    msg = str(msg).replace(key, "***") if key else str(msg)
    return " ".join(msg.split())[:200]


def run() -> int:
    v = sys.version_info
    _add("OK" if v >= (3, 10) else "FAIL", f"Python {v.major}.{v.minor}", "" if v >= (3, 10) else "choose 3.11 or 3.12 in Setup Python App")

    for k in ("SECRET_KEY", "ENCRYPTION_KEY", "BASE_URL"):
        _add("OK" if env(k) else "FAIL", f"{k} set", "" if env(k) else "add it to .env (python cli.py gen-keys makes the keys)")
    base = env("BASE_URL")
    if base and not base.startswith("https://"):
        _add("WARN", "BASE_URL uses https", "use https://applyover.com in production")
    if base.startswith("https://") and env("COOKIE_SECURE", "1") in ("0", "false"):
        _add("WARN", "COOKIE_SECURE", "set COOKIE_SECURE=1 on a real https site")

    d = settings.DATA_DIR
    try:
        d.mkdir(parents=True, exist_ok=True)
        t = d / ".write-test"
        t.write_text("ok")
        t.unlink()
        _add("OK", f"Data folder writable ({d})")
    except OSError as e:
        _add("FAIL", f"Data folder writable ({d})", str(e))
    if "public_html" in str(d.resolve()):
        _add("FAIL", "Data folder is private", "it is inside public_html: CVs could be downloadable. Move the app or set DATA_DIR")
    pw = settings.ROOT / "passenger_wsgi.py"
    if pw.exists() and "a2wsgi" not in pw.read_text(errors="ignore"):
        _add("FAIL", "passenger_wsgi.py is ApplyOver's", "cPanel replaced it with its template. Run: git checkout -- passenger_wsgi.py")
    env_file = settings.ROOT / ".env"
    if env_file.exists():
        mode = env_file.stat().st_mode & 0o777
        _add("OK" if mode & 0o077 == 0 else "WARN", ".env permissions",
             "" if mode & 0o077 == 0 else f"currently {oct(mode)}; run: chmod 600 .env")
        if "public_html" in str(env_file.resolve()):
            _add("FAIL", ".env is private", "it is inside public_html")

    try:
        c = sqlite3.connect(str(d / "check.db"))
        mode = c.execute("PRAGMA journal_mode=WAL").fetchone()[0]
        c.execute("CREATE TABLE IF NOT EXISTS t(x)")
        c.close()
        for suffix in ("", "-wal", "-shm"):
            p = d / f"check.db{suffix}"
            if p.exists():
                p.unlink()
        _add("OK" if mode.lower() == "wal" else "WARN", f"SQLite ({sqlite3.sqlite_version}, journal {mode})")
    except Exception as e:  # noqa: BLE001
        _add("FAIL", "SQLite", str(e))

    for name, url in (("Job source (Remotive)", "https://remotive.com/api/remote-jobs?limit=1"),
                      ("Job source (Arbeitnow)", "https://www.arbeitnow.com/api/job-board-api")):
        try:
            r = httpx.get(url, timeout=20, headers={"User-Agent": "ApplyOver check"})
            _add("OK" if r.status_code < 400 else "WARN", f"Outbound HTTPS: {name}", f"HTTP {r.status_code}")
        except Exception as e:  # noqa: BLE001
            _add("FAIL", f"Outbound HTTPS: {name}", f"{type(e).__name__}: {e}"[:160])

    if env("LLM_BASE_URL") and env("LLM_API_KEY"):
        try:
            from .llm import GEMINI_API, _model_path, is_gemini
            if is_gemini(env("LLM_BASE_URL")):
                # the same call the app makes: a tiny generateContent with the configured model
                r = httpx.post(f"{GEMINI_API}/{_model_path(env('LLM_MODEL'))}:generateContent", timeout=30,
                               headers={"x-goog-api-key": env("LLM_API_KEY")},
                               json={"contents": [{"parts": [{"text": "Reply with OK"}]}],
                                     "generationConfig": {"maxOutputTokens": 20}})
            else:
                r = httpx.get(env("LLM_BASE_URL").rstrip("/") + "/models", timeout=20,
                              headers={"Authorization": f"Bearer {env('LLM_API_KEY')}"})
            _add("OK" if r.status_code < 400 else "FAIL", "AI provider key works",
                 f"HTTP {r.status_code}" + ("" if r.status_code < 400 else f": {_err(r)}"))
        except Exception as e:  # noqa: BLE001
            _add("FAIL", "AI provider reachable", str(e)[:160])
        from . import batch
        _add("OK" if batch.available() else "WARN", "Nightly batch scoring (half price)",
             "" if batch.available() else "only with a Gemini key; scoring will be instant")
    else:
        _add("WARN", "AI provider", "LLM_BASE_URL / LLM_API_KEY not set: the app runs on free keyword scoring and templates")

    if env("SMTP_HOST") and env("SMTP_USER"):
        try:
            port = int(env("SMTP_PORT", "587"))
            ctx = ssl.create_default_context()
            if port == 465:
                s = smtplib.SMTP_SSL(env("SMTP_HOST"), port, context=ctx, timeout=20)
            else:
                s = smtplib.SMTP(env("SMTP_HOST"), port, timeout=20)
                s.starttls(context=ctx)
            s.login(env("SMTP_USER"), env("SMTP_PASSWORD"))
            s.quit()
            _add("OK", f"Email login ({env('SMTP_HOST')}:{port})")
        except ssl.SSLCertVerificationError:
            _add("FAIL", "Email login", f"the certificate doesn't cover {env('SMTP_HOST')}. Use the server name from "
                 "cPanel > Email Accounts > Connect Devices (Outgoing Server, SSL/TLS) as SMTP_HOST")
        except Exception as e:  # noqa: BLE001
            _add("FAIL", "Email login", f"{type(e).__name__}: {e}"[:160])
    else:
        _add("FAIL", "Email (SMTP) settings", "needed for sign-up verification and password reset")

    if env("PADDLE_API_KEY"):
        _add("OK" if env("PADDLE_WEBHOOK_SECRET") else "WARN", "Paddle webhook secret",
             "" if env("PADDLE_WEBHOOK_SECRET") else "Pro upgrades won't activate without it")
    else:
        _add("WARN", "Paddle", "not set: only the Free plan is available")

    width = max(len(w) for _, w, _ in RESULTS)
    for level, what, detail in RESULTS:
        print(f"[{level:4}] {what.ljust(width)}  {detail}")
    fails = sum(1 for r in RESULTS if r[0] == "FAIL")
    print(f"\n{fails} problem(s) to fix." if fails else "\nAll required checks passed.")
    return 1 if fails else 0


if __name__ == "__main__":
    os.chdir(settings.ROOT)
    sys.exit(run())
