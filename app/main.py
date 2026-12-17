"""ApplyOver — free AI job-application service by Barmageyat.

Pages : /  (landing)  /register  /login  /app  /admin  /privacy  /terms
APIs  : /api/auth/*  /api/me/*  /api/matches/*  /api/ads/*  /api/ext/* (browser extension)  /api/admin/*
"""
from __future__ import annotations

import csv
import io
import json
import logging
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import db, mailer, pipeline
from .consent import CONSENTS
from .cv_parser import extract_text, parse_profile
from .cvstore import ALLOWED, MAX_BYTES, cv_ext, read_cv, store_cv
from .letters import answer_question, draft_cover_letter
from .llm import PROVIDERS, QuotaLLM, client_for
from .matcher import keyword_score
from .security import encrypt_str, hash_password, new_token, sha, sign, unsign, verify_password
from .settings import DATA_DIR, ROOT, env, load_config
from .sources.base import make_job

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")
HERE = Path(__file__).parent
TPL = HERE / "templates"
COOKIE = "as_sid"

db.init_db()  # Passenger (WSGI) does not run ASGI startup events
app = FastAPI(title="ApplyOver", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")
app.add_middleware(GZipMiddleware, minimum_size=800)


@app.exception_handler(404)
async def not_found_handler(request: Request, exc):
    if request.url.path.startswith("/api/") or "text/html" not in request.headers.get("accept", ""):
        return JSONResponse({"detail": getattr(exc, "detail", "Not Found")}, status_code=404)
    from . import pages
    return HTMLResponse(pages.not_found("ar" if request.url.path.startswith("/ar") else "en"), status_code=404)


# ================================================================== helpers
def ip_of(req: Request) -> str:
    return (req.headers.get("x-forwarded-for") or (req.client.host if req.client else "")).split(",")[0].strip()


_hits: Dict[str, list] = defaultdict(list)


def rate_limit(key: str, limit: int, window: int) -> None:
    now = time.time()
    _hits[key] = [t for t in _hits[key] if now - t < window]
    if len(_hits[key]) >= limit:
        raise HTTPException(429, "Too many attempts — please wait a few minutes")
    _hits[key].append(now)


def base_url(req: Request) -> str:
    return env("BASE_URL") or str(req.base_url).rstrip("/")


PAGE_HEADS = {
    "auth.html": ("Sign in or create your free account | ApplyOver", "Sign in to ApplyOver.", "/login", True),
    "app.html": ("My job search | ApplyOver", "Your ApplyOver dashboard.", "/app", True),
    "admin.html": ("Admin | ApplyOver", "Admin.", "/admin", True),
    "legal.html": None,  # set per document below
}


def page(name: str, **repl) -> HTMLResponse:
    from . import seo
    html = (TPL / name).read_text(encoding="utf-8")
    if "{{HEAD}}" in html and "HEAD" not in repl:
        t, d, pth, noidx = PAGE_HEADS.get(name) or ("ApplyOver", "", "/", True)
        repl["HEAD"] = seo.head(t, d, pth, noindex=noidx)
    for k, v in repl.items():
        html = html.replace("{{" + k + "}}", v)
    return HTMLResponse(seo.bust(html))


def spawn(*args: str) -> None:
    log_file = open(DATA_DIR / "cron.log", "a")
    subprocess.Popen([sys.executable, str(ROOT / "cli.py"), *args], cwd=str(ROOT), stdout=log_file, stderr=log_file,
                     stdin=subprocess.DEVNULL, start_new_session=True)


def counter(key: str) -> int:
    return int(db.kv_get(key, "0") or 0)


def bump(key: str) -> None:
    db.kv_set(key, str(counter(key) + 1))


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    path = request.url.path
    if path.startswith(("/app", "/admin", "/api/", "/go/", "/login", "/register", "/reset", "/verify", "/unsubscribe")):
        resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    if path.startswith("/static/"):
        resp.headers["Cache-Control"] = "public, max-age=604800"
    return resp


def current_user(request: Request) -> Optional[dict]:
    u = db.session_user(request.cookies.get(COOKIE))
    if u:
        db.touch_active(u)
    return u


def require_user(request: Request) -> dict:
    u = current_user(request)
    if not u:
        raise HTTPException(401, "login required")
    return u


def require_admin(request: Request) -> dict:
    u = require_user(request)
    if u["role"] != "admin":
        raise HTTPException(403, "admins only")
    return u


def ext_user(request: Request) -> dict:
    u = db.get_user_by_ext_token(request.headers.get("x-ext-token", ""))
    if not u:
        raise HTTPException(401, "invalid extension token — connect the extension again from Settings")
    return u


def set_session(resp: Response, user_id: int) -> None:
    token = new_token()
    db.create_session(user_id, token)
    resp.set_cookie(COOKIE, token, max_age=60 * 60 * 24 * 30, httponly=True, samesite="lax",
                    secure=env("COOKIE_SECURE", "1") == "1")


# ================================================================== pages
@app.get("/", response_class=HTMLResponse)
def landing(request: Request):
    from . import pages
    return HTMLResponse(pages.landing("en"))


@app.get("/ar", response_class=HTMLResponse)
def landing_ar():
    from . import pages
    return HTMLResponse(pages.landing("ar"))


@app.get("/guides", response_class=HTMLResponse)
def guides_index():
    from . import pages
    return HTMLResponse(pages.guides_index("en"))


@app.get("/ar/guides", response_class=HTMLResponse)
def guides_index_ar():
    from . import pages
    return HTMLResponse(pages.guides_index("ar"))


@app.get("/guides/{slug}", response_class=HTMLResponse)
def guide_en(slug: str):
    return _guide("en", slug)


@app.get("/ar/guides/{slug}", response_class=HTMLResponse)
def guide_ar(slug: str):
    return _guide("ar", slug)


def _guide(lang: str, slug: str):
    from . import content, pages
    g = content.find_guide(lang, slug)
    if not g:
        return HTMLResponse(pages.not_found(lang), status_code=404)
    return HTMLResponse(pages.guide(g))


@app.get("/robots.txt", response_class=PlainTextResponse)
def robots():
    from . import seo
    return seo.robots_txt()


@app.get("/sitemap.xml")
def sitemap():
    from . import pages, seo
    return Response(seo.sitemap_xml(pages.sitemap_pages()), media_type="application/xml")


@app.get("/llms.txt", response_class=PlainTextResponse)
def llms():
    from . import pages
    return pages.llms_txt()


@app.get("/site.webmanifest")
def webmanifest():
    from . import seo
    return JSONResponse(seo.manifest(), media_type="application/manifest+json")


@app.get("/favicon.ico")
def favicon():
    return FileResponse(HERE / "static" / "favicon.ico", headers={"Cache-Control": "public, max-age=604800"})


@app.get("/login", response_class=HTMLResponse)
def login_page():
    return page("auth.html", MODE="login")


@app.get("/register", response_class=HTMLResponse)
def register_page():
    return page("auth.html", MODE="register")


@app.get("/reset", response_class=HTMLResponse)
def reset_page():
    return page("auth.html", MODE="reset")


@app.get("/app", response_class=HTMLResponse)
def app_page(request: Request):
    if not current_user(request):
        return RedirectResponse("/login", 303)
    return page("app.html")


@app.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request):
    u = current_user(request)
    if not u:
        return RedirectResponse("/login", 303)
    if u["role"] != "admin":
        return RedirectResponse("/app", 303)
    return page("admin.html")


@app.get("/pricing", response_class=HTMLResponse)
def pricing():
    from . import pages, plans
    prices = [{"label": v.get("label"), "plan": v.get("plan")} for v in load_config()["billing"].get("prices", {}).values()]
    return HTMLResponse(pages.pricing(plans.plans(), prices))


@app.get("/api/plans")
def public_plans():
    from . import plans
    return {"plans": plans.plans(), "prices": [{"label": v.get("label"), "note": v.get("note"), "plan": v.get("plan")}
                                               for v in load_config()["billing"].get("prices", {}).values()]}


@app.get("/privacy", response_class=HTMLResponse)
def privacy():
    from . import seo
    return _legal("privacy", seo.head(
        "Privacy Policy | ApplyOver — Free AI Job Applications",
        "How ApplyOver (by Barmageyat) collects, uses and protects your CV and data, and how to export or delete it.", "/privacy"))


@app.get("/terms", response_class=HTMLResponse)
def terms():
    from . import seo
    return _legal("terms", seo.head(
        "Terms of Use | ApplyOver — Free AI Job Applications",
        "The terms for using ApplyOver's free AI job-application service, the browser extension and the optional Pro plan.", "/terms"))


def _legal(doc: str, head: str) -> HTMLResponse:
    """Render only the requested document (one <h1> per page)."""
    html = (TPL / "legal.html").read_text(encoding="utf-8").replace("{{HEAD}}", head)
    other = "terms" if doc == "privacy" else "privacy"
    html = re.sub(rf'<div class="doc card" id="{other}">.*?</div>\s*(?=<div class="doc card"|<script)', "", html, flags=re.S)
    html = re.sub(r"<script>\s*const doc = .*?</script>", "", html, flags=re.S)
    from . import seo
    return HTMLResponse(seo.bust(html))


@app.get("/verify", response_class=HTMLResponse)
def verify(t: str):
    uid = unsign("verify", t)
    if uid and db.get_user(int(uid)):
        db.update_user(int(uid), verified=1)
        return RedirectResponse("/app?verified=1", 303)
    return HTMLResponse("<p>This verification link is invalid or expired.</p>", 400)


@app.get("/unsubscribe", response_class=HTMLResponse)
def unsubscribe(t: str, request: Request):
    uid = unsign("unsub", t)
    if not uid or not db.get_user(int(uid)):
        return HTMLResponse("<p>Invalid link.</p>", 400)
    db.record_consent(int(uid), "marketing", False, load_config()["consent_version"], ip_of(request), "unsubscribe-link")
    return HTMLResponse("<body style='font-family:sans-serif;padding:40px'><h2>You're unsubscribed</h2>"
                        "<p>You will no longer receive product emails from Barmageyat. Your ApplyOver account is unchanged.</p>"
                        "<p dir='rtl'>تم إلغاء اشتراكك في رسائل منتجات Barmageyat. حسابك في ApplyOver لم يتغير.</p></body>")


# ================================================================== auth
@app.get("/api/consents/texts")
def consent_texts():
    return {"version": load_config()["consent_version"], "items": CONSENTS}


class Register(BaseModel):
    email: str
    password: str
    display_name: str = ""
    country: str = ""
    consents: Dict[str, bool]


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@app.post("/api/auth/register")
def register(body: Register, request: Request):
    rate_limit(f"reg:{ip_of(request)}", 5, 3600)
    email = body.email.lower().strip()
    if not EMAIL_RE.match(email):
        raise HTTPException(400, "Enter a valid email")
    if len(body.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    if not body.consents.get("service"):
        raise HTTPException(400, "You must accept the Terms and Privacy Policy to use the service")
    if db.get_user_by_email(email):
        raise HTTPException(400, "An account with this email already exists")
    smtp = mailer.configured()
    uid = db.create_user(email, hash_password(body.password), body.display_name.strip()[:80],
                         verified=not smtp, country=body.country.strip()[:60])
    version, ua = load_config()["consent_version"], request.headers.get("user-agent", "")
    for purpose in db.PURPOSES:  # record every choice, including the "no"s
        db.record_consent(uid, purpose, bool(body.consents.get(purpose)), version, ip_of(request), ua)
    if smtp:
        link = f"{base_url(request)}/verify?t={sign('verify', str(uid), 3 * 86400)}"
        mailer.send(email, "Confirm your ApplyOver email",
                    f"Welcome to ApplyOver!\n\nConfirm your email address:\n{link}\n\nIf you didn't sign up, ignore this email.")
    resp = JSONResponse({"ok": True, "verify_sent": smtp})
    set_session(resp, uid)
    return resp


class Login(BaseModel):
    email: str
    password: str


@app.post("/api/auth/login")
def login(body: Login, request: Request):
    rate_limit(f"login:{ip_of(request)}", 10, 900)
    rate_limit(f"login:{body.email.lower()}", 10, 900)
    u = db.get_user_by_email(body.email)
    if not u or not verify_password(body.password, u["pw_hash"]) or u["disabled"]:
        raise HTTPException(401, "Wrong email or password")
    resp = JSONResponse({"ok": True, "role": u["role"]})
    set_session(resp, u["id"])
    return resp


@app.post("/api/auth/logout")
def logout(request: Request):
    tok = request.cookies.get(COOKIE)
    if tok:
        db.delete_session(tok)
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE)
    return resp


class Forgot(BaseModel):
    email: str


@app.post("/api/auth/forgot")
def forgot(body: Forgot, request: Request):
    rate_limit(f"forgot:{ip_of(request)}", 5, 3600)
    u = db.get_user_by_email(body.email)
    if u and mailer.configured():
        link = f"{base_url(request)}/reset?t={sign('reset', str(u['id']) + ':' + u['pw_hash'][-12:], 3600)}"
        mailer.send(u["email"], "Reset your ApplyOver password", f"Reset your password (valid for 1 hour):\n{link}")
    return {"ok": True, "message": "If that email has an account, a reset link is on its way."}


class Reset(BaseModel):
    token: str
    password: str


@app.post("/api/auth/reset")
def reset(body: Reset):
    val = unsign("reset", body.token)
    if not val or len(body.password) < 8:
        raise HTTPException(400, "Link expired or password too short")
    uid, fp = val.split(":", 1)
    u = db.get_user(int(uid))
    if not u or u["pw_hash"][-12:] != fp:  # link dies once the password changes
        raise HTTPException(400, "Link already used")
    db.update_user(u["id"], pw_hash=hash_password(body.password))
    db.delete_user_sessions(u["id"])
    return {"ok": True}


# ================================================================== me
def _extension_info() -> dict:
    x = load_config().get("extension") or {}
    ids = [i.strip() for i in (list(x.get("ids") or []) + env("EXTENSION_IDS").split(",")) if i and i.strip()]
    return {"chrome_store_url": x.get("chrome_store_url") or "", "edge_store_url": x.get("edge_store_url") or "",
            "ids": list(dict.fromkeys(ids)), "zip": "/static/applyover-extension.zip"}


def me_payload(u: dict) -> dict:
    prof = db.get_profile(u["id"])
    client = client_for(u)
    return {
        "id": u["id"], "email": u["email"], "display_name": u["display_name"], "role": u["role"],
        "verified": bool(u["verified"]), "country": u["country"],
        "consents": db.current_consents(u["id"]), "has_cv": bool(prof["cv_path"]), "cv_name": prof["cv_name"],
        "own_ai": bool(u.get("llm_key_enc")), "ai_provider": u.get("llm_provider"),
        "ai_configured": bool(client.base_url and client.model),
        "ai_left_today": client.remaining if isinstance(client, QuotaLLM) else None,
        "extension_connected": bool(u.get("ext_token_hash")),
        "extension": _extension_info(),
        "has_preferences": db.get_preferences(u["id"]) is not None,
        "plan": _plan_name(u),
        "limits": load_config()["limits"],
    }


@app.get("/api/me")
def me(u: dict = Depends(require_user)):
    return me_payload(u)


@app.get("/api/me/profile")
def get_profile(u: dict = Depends(require_user)):
    return db.get_profile(u["id"])["data"]


@app.put("/api/me/profile")
def put_profile(profile: dict, u: dict = Depends(require_user)):
    db.save_profile(u["id"], profile)
    return {"ok": True}


KEEP_FIELDS = ("expected_salary", "current_salary", "notice_period", "nationality", "needs_sponsorship",
               "willing_to_relocate", "current_company", "github_url", "website", "search_titles",
               "search_locations", "exclude_keywords", "min_score", "availability", "expected_rate", "open_to",
               "answers", "learning_skills", "ignored_skills", "confirmed_skills")


@app.post("/api/me/cv")
def upload_cv(file: UploadFile = File(...), u: dict = Depends(require_user)):
    key = f"cvup:{u['id']}:{db.today()}"
    if counter(key) >= load_config()["limits"]["cv_uploads_per_day"]:
        raise HTTPException(429, "Daily CV upload limit reached — try again tomorrow")
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED:
        raise HTTPException(400, "Upload a PDF, DOCX or TXT CV")
    raw = file.file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise HTTPException(400, "CV must be under 5 MB")
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d) / f"cv{ext}"
        tmp.write_bytes(raw)
        try:
            text = extract_text(tmp)
        except Exception:  # noqa: BLE001
            raise HTTPException(400, "Couldn't read this file")
    if len(text) < 100:
        raise HTTPException(400, "Couldn't read text from this CV (scanned image?). Try a text-based PDF or DOCX.")
    bump(key)
    old = db.get_profile(u["id"])["data"]
    profile = parse_profile(text, client_for(u))
    for k in KEEP_FIELDS:
        if old.get(k):
            profile[k] = old[k]
    # skills the user confirmed with "I have this" survive a new CV upload
    profile["skills"] = list(dict.fromkeys((profile.get("skills") or []) + (old.get("confirmed_skills") or [])))
    path = store_cv(u["id"], raw, ext)
    safe_name = re.sub(r"[^\w .()-]", "", Path(file.filename or f"CV{ext}").name)[:80] or f"CV{ext}"
    db.save_profile(u["id"], profile, path, safe_name, text)
    return {"profile": profile}


@app.get("/api/me/cv")
def download_cv(u: dict = Depends(require_user)):
    prof = db.get_profile(u["id"])
    if not prof["cv_path"]:
        raise HTTPException(404)
    return Response(read_cv(prof), media_type=ALLOWED.get(cv_ext(prof), "application/octet-stream"),
                    headers={"Content-Disposition": f'attachment; filename="{prof["cv_name"]}"'})


class ConsentUpdate(BaseModel):
    talent_pool: Optional[bool] = None
    marketing: Optional[bool] = None


@app.put("/api/me/consents")
def update_consents(body: ConsentUpdate, request: Request, u: dict = Depends(require_user)):
    cur = db.current_consents(u["id"])
    version, ua = load_config()["consent_version"], request.headers.get("user-agent", "")
    for purpose, val in body.model_dump().items():
        if val is not None and val != cur.get(purpose):
            db.record_consent(u["id"], purpose, val, version, ip_of(request), ua)
    return db.current_consents(u["id"])


@app.get("/api/me/consents/history")
def consent_history(u: dict = Depends(require_user)):
    return db.consent_history(u["id"])


class AiKey(BaseModel):
    provider: str
    api_key: str


@app.put("/api/me/ai")
def set_ai(body: AiKey, u: dict = Depends(require_user)):
    if body.provider not in PROVIDERS or len(body.api_key.strip()) < 10:
        raise HTTPException(400, "Choose a provider and paste a valid key")
    db.update_user(u["id"], llm_provider=body.provider, llm_key_enc=encrypt_str(body.api_key.strip()))
    return {"ok": True}


@app.delete("/api/me/ai")
def clear_ai(u: dict = Depends(require_user)):
    db.update_user(u["id"], llm_provider=None, llm_key_enc=None)
    return {"ok": True}


@app.post("/api/me/ext-token")
def new_ext_token(u: dict = Depends(require_user)):
    tok = "asx_" + new_token(24)
    db.update_user(u["id"], ext_token_hash=sha(tok))
    return {"token": tok}


@app.delete("/api/me/ext-token")
def revoke_ext_token(u: dict = Depends(require_user)):
    db.update_user(u["id"], ext_token_hash=None)
    return {"ok": True}


class PasswordChange(BaseModel):
    current: str
    new: str


@app.post("/api/me/password")
def change_password(body: PasswordChange, request: Request, u: dict = Depends(require_user)):
    if not verify_password(body.current, u["pw_hash"]) or len(body.new) < 8:
        raise HTTPException(400, "Current password is wrong or new password too short")
    db.update_user(u["id"], pw_hash=hash_password(body.new))
    db.delete_user_sessions(u["id"])
    resp = JSONResponse({"ok": True})
    set_session(resp, u["id"])
    return resp


@app.get("/api/me/export")
def export_data(u: dict = Depends(require_user)):
    """Right of access: everything we hold about the user, as JSON."""
    prof = db.get_profile(u["id"])
    data = {
        "account": {k: u[k] for k in ("email", "display_name", "country", "role", "created_at", "last_login")},
        "profile": prof["data"], "cv_file_name": prof["cv_name"], "cv_text": prof["cv_text"],
        "consent_history": db.consent_history(u["id"]),
        "feature_interest": db.get_interest(u["id"]),
        "applications": [{k: m[k] for k in ("title", "company", "location", "url", "status", "score", "cover_letter",
                                              "applied_at")} for m in db.list_matches(u["id"], limit=5000)],
    }
    return Response(json.dumps(data, ensure_ascii=False, indent=2), media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="applyover-my-data.json"'})


class InterestIn(BaseModel):
    feature: str
    answer: bool


@app.get("/api/me/interest")
def my_interest(u: dict = Depends(require_user)):
    return db.get_interest(u["id"])


@app.post("/api/me/interest")
def save_interest(body: InterestIn, u: dict = Depends(require_user)):
    if body.feature not in db.INTEREST_FEATURES:
        raise HTTPException(400, "Unknown feature")
    db.set_interest(u["id"], body.feature, body.answer)
    return {"ok": True}


class DeleteAccount(BaseModel):
    password: str


@app.post("/api/me/delete")
def delete_account(body: DeleteAccount, u: dict = Depends(require_user)):
    if not verify_password(body.password, u["pw_hash"]):
        raise HTTPException(400, "Wrong password")
    db.delete_user(u["id"])
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE)
    return resp


@app.get("/api/me/stats")
def my_stats(u: dict = Depends(require_user)):
    s = db.match_stats(u["id"])
    from .plans import limits_for
    s["daily_limit"] = limits_for(u)["applications_per_day"]
    s["refreshing"] = db.running("refresh", u["id"])
    s["extension_last_seen"] = db.kv_get(f"ext_seen:{u['id']}")
    return s


@app.post("/api/me/refresh")
def refresh(u: dict = Depends(require_user)):
    from . import plans
    key = f"refresh:{u['id']}:{db.today()}"
    max_refresh = 20 if plans.has_feature(u, "priority_refresh") else 3
    if counter(key) >= max_refresh:
        return {"started": False, "message": f"You can refresh {max_refresh} times a day on your plan — new jobs also arrive automatically every morning"}
    if db.running("refresh", u["id"]):
        return {"started": False, "message": "Already looking for jobs"}
    if not db.get_profile(u["id"])["cv_path"]:
        return {"started": False, "message": "Upload your CV first"}
    bump(key)
    spawn("user", str(u["id"]))
    return {"started": True}


# ================================================================== job-preferences questionnaire
@app.get("/api/questionnaire")
def questionnaire(u: dict = Depends(require_user)):
    from .questionnaire import options
    return {"options": options(), "answers": db.get_preferences(u["id"])}


@app.put("/api/me/preferences")
def save_preferences(answers: dict, u: dict = Depends(require_user)):
    from .questionnaire import AVAILABILITY, clean
    try:
        p = clean(answers)
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.save_preferences(u["id"], p)
    # the answers also drive this user's own job search
    prof = db.get_profile(u["id"])
    d = prof["data"]
    d["search_titles"] = list(dict.fromkeys(p["desired_titles"] + (d.get("search_titles") or [])))[:6]
    d["search_locations"] = p["target_countries"] + (["Remote"] if "remote" in p["work_modes"] else [])
    d["open_to"] = list(dict.fromkeys(p["employment_types"] + (["remote"] if "remote" in p["work_modes"] else [])))
    if p["salary_amount"]:
        d["expected_salary"] = f"{p['salary_amount']:,.0f} {p['salary_currency']} per {'year' if p['salary_period'] == 'yearly' else 'month'}"
    if p["relocate"]:
        d["willing_to_relocate"] = {"yes": "Yes", "no": "No", "maybe": "Open to discuss"}[p["relocate"]]
    if p["availability"] and not d.get("notice_period"):
        d["notice_period"] = AVAILABILITY[p["availability"]]
    db.save_profile(u["id"], d)
    rescore_keywords(u["id"], d)
    return {"ok": True}


# ================================================================== CV check, gaps, learning (no AI)
@app.get("/api/me/insights")
def my_insights(u: dict = Depends(require_user)):
    from .insights import cv_check, gap_analysis
    prof = db.get_profile(u["id"])
    if not prof["cv_path"]:
        return {"has_cv": False}
    gaps = gap_analysis(u["id"], prof["data"])
    return {"has_cv": True, "cv": cv_check(prof["data"], prof["cv_text"], prof["cv_name"], gaps), "gaps": gaps}


class SkillAction(BaseModel):
    skill: str
    action: str  # have | learning | ignore | reset


@app.post("/api/me/skills")
def skill_action(body: SkillAction, u: dict = Depends(require_user)):
    from .skills import canonical
    sk = canonical(body.skill)[:60]
    if not sk or body.action not in ("have", "learning", "ignore", "reset"):
        raise HTTPException(400, "bad request")
    prof = db.get_profile(u["id"])
    p = prof["data"]
    lists = {k: [x for x in (p.get(k) or []) if canonical(x) != sk]
             for k in ("skills", "learning_skills", "ignored_skills", "confirmed_skills")}
    if body.action == "have":
        lists["skills"].append(sk)
        lists["confirmed_skills"].append(sk)
    elif body.action == "learning":
        lists["learning_skills"].append(sk)
    elif body.action == "ignore":
        lists["ignored_skills"].append(sk)
    p.update(lists)
    db.save_profile(u["id"], p)
    rescored = rescore_keywords(u["id"], p) if body.action in ("have", "reset") else 0
    return {"ok": True, "rescored": rescored}


def rescore_keywords(user_id: int, profile: dict) -> int:
    """Skills changed -> refresh the free keyword scores and gap lists of open matches (no AI)."""
    import json as _json

    from .pipeline import user_search_prefs
    from .skills import user_skill_set
    prefs = user_search_prefs(profile, load_config())
    scfg = {"locations": prefs["locations"], "exclude_keywords": prefs["exclude_keywords"], "keywords": prefs["keywords"]}
    have = user_skill_set(profile)
    n = 0
    for m in db.list_matches(user_id, status="ready,low_match,new", limit=1000):
        job = db.get_job(m["job_id"]) or {}
        ks, reasons = keyword_score(profile, job, scfg)
        missing = [sk for sk in _json.loads(job.get("skills") or "[]") if sk not in have][:6]
        fields = {"keyword_score": ks, "missing_skills": missing}
        if m.get("score") is None or m.get("score") == m.get("keyword_score"):  # not AI-scored: keep score in sync
            fields["score"] = ks
            if m["status"] in ("ready", "low_match"):
                fields["status"] = "ready" if ks >= prefs["min_score"] else "low_match"
        db.update_match(m["id"], **fields)
        n += 1
    return n


@app.get("/api/me/answers")
def get_answers(u: dict = Depends(require_user)):
    return db.get_profile(u["id"])["data"].get("answers") or {}


@app.put("/api/me/answers")
def put_answers(answers: Dict[str, Dict[str, str]], u: dict = Depends(require_user)):
    prof = db.get_profile(u["id"])
    prof["data"]["answers"] = {k[:160]: {"question": v.get("question", "")[:300], "answer": v.get("answer", "")[:1000]}
                               for k, v in list(answers.items())[:300] if v.get("answer")}
    db.save_profile(u["id"], prof["data"])
    return {"ok": True}


# ================================================================== billing & plans
@app.get("/api/billing")
def billing_info(u: dict = Depends(require_user)):
    from . import billing, plans
    return {"summary": plans.summary(u), "plans": plans.plans(), "checkout": billing.provider().client_config(u)}


@app.post("/api/billing/portal")
def billing_portal(u: dict = Depends(require_user)):
    from . import billing
    try:
        url = billing.provider().portal_url(u)
    except Exception as e:  # noqa: BLE001
        log.warning("portal failed: %s", e)
        url = None
    if not url:
        raise HTTPException(400, "No paid subscription to manage yet")
    return {"url": url}


@app.post("/api/billing/webhook/{name}")
async def billing_webhook(name: str, request: Request):
    """Called by the payment provider. Verified by signature, processed once per event id."""
    from . import billing
    if name not in billing.PROVIDERS:
        raise HTTPException(404)
    prov = billing.provider(name)
    raw = await request.body()
    if not prov.verify(raw, {k.lower(): v for k, v in request.headers.items()}):
        raise HTTPException(401, "bad signature")
    event = json.loads(raw)
    event_id = event.get("event_id") or event.get("notification_id") or sha(raw.decode("utf-8", "ignore"))
    with db.tx() as c:
        if c.execute("SELECT 1 FROM billing_events WHERE event_id=?", (event_id,)).fetchone():
            return {"ok": True, "duplicate": True}
    result = prov.handle(event)
    db.record_billing_event(event_id, name, event.get("event_type", ""), result.get("user_id"),
                            result.get("amount_minor"), result.get("currency"))
    return {"ok": True}


# ================================================================== Pro features
INTERVIEW_PROMPT = """Prepare this candidate for an interview for the job below.
Return JSON: {{"questions": [{{"q": "...", "why": "what the interviewer is checking", "tip": "how to answer using THIS candidate's real experience"}}]}}
with 8 questions: 3 technical on the job's key skills, 3 behavioural, 2 about motivation/fit. Tips must only use facts from the CV.

JOB: {title} at {company}
\"\"\"{description}\"\"\"
CV:
\"\"\"{cv}\"\"\"
"""


@app.post("/api/matches/{mid}/interview")
def interview_prep(mid: int, u: dict = Depends(require_user)):
    from . import plans
    from .llm import parse_json
    from .skills import pretty
    if not plans.has_feature(u, "interview_prep"):
        raise HTTPException(402, "Interview preparation is a Pro feature")
    m = db.get_match(u["id"], mid)
    if not m:
        raise HTTPException(404)
    cached = db.kv_get(f"interview:{mid}")
    if cached:
        return json.loads(cached)
    p = db.get_profile(u["id"])
    client = client_for(u)
    data = parse_json(client.chat(INTERVIEW_PROMPT.format(title=m["title"], company=m["company"],
                                                          description=(m.get("description") or "")[:5000],
                                                          cv=p["cv_text"][:7000]), max_tokens=1400)) if client.enabled else None
    if not isinstance(data, dict) or not data.get("questions"):
        job = db.get_job(m["job_id"]) or {}
        skills = [pretty(x) for x in json.loads(job.get("skills") or "[]")[:3]] or ["the main tools in this role"]
        data = {"questions": [
            *[{"q": f"Tell us about a project where you used {sk}.", "why": f"Real, hands-on {sk} experience",
               "tip": "Use the STAR method: situation, task, what YOU did, measurable result."} for sk in skills],
            {"q": "Describe a difficult problem you solved at work.", "why": "Problem-solving and ownership",
             "tip": "Pick a real example from your CV and end with the result."},
            {"q": "Tell us about a disagreement with a colleague and how you handled it.", "why": "Teamwork",
             "tip": "Show you listened, found common ground, and focus on the outcome."},
            {"q": "What was your biggest achievement in your last role?", "why": "Impact",
             "tip": "Quantify it: time saved, cost reduced, users served."},
            {"q": f"Why do you want to work at {m['company'] or 'this company'}?", "why": "Motivation",
             "tip": "Mention something specific about the company and connect it to your experience."},
            {"q": "Where do you see yourself in 3 years?", "why": "Fit and ambition",
             "tip": "Tie your growth to what this role offers."}],
            "template": True}
    else:
        data["template"] = False
    db.kv_set(f"interview:{mid}", json.dumps(data, ensure_ascii=False))
    return data


@app.get("/api/me/salary-insights")
def salary_insights(u: dict = Depends(require_user)):
    from . import analytics, plans
    pref = db.get_preferences(u["id"])
    if not pref:
        return {"needs_preferences": True}
    full = plans.has_feature(u, "salary_insights_full")
    return {"full": full, **analytics.user_insights(pref, full)}


# ================================================================== matches
@app.get("/api/matches")
def matches(status: Optional[str] = None, q: Optional[str] = None, u: dict = Depends(require_user)):
    rows = db.list_matches(u["id"], status, q)
    for r in rows:
        r["description"] = (r.get("description") or "")[:200]
    return rows


@app.get("/api/matches/{mid}")
def match(mid: int, u: dict = Depends(require_user)):
    m = db.get_match(u["id"], mid)
    if not m:
        raise HTTPException(404)
    if not m.get("cover_letter") and m["status"] in ("ready", "low_match", "new", "approved", "needs_you"):
        m["cover_letter"] = pipeline.ensure_letter(u, m)  # written on first open, then kept
    m["screenshots"] = sorted(p.name for p in (DATA_DIR / "screenshots").glob(f"u{u['id']}_m{mid}_*.png"))
    return m


class MatchPatch(BaseModel):
    cover_letter: Optional[str] = None
    status: Optional[str] = None


@app.patch("/api/matches/{mid}")
def patch_match(mid: int, body: MatchPatch, u: dict = Depends(require_user)):
    if not db.get_match(u["id"], mid):
        raise HTTPException(404)
    f = {k: v for k, v in body.model_dump().items() if v is not None}
    if "status" in f and f["status"] not in ("rejected", "applied", "ready"):
        raise HTTPException(400, "bad status")
    if f.get("status") == "applied":
        f["applied_at"] = db.now()
    db.update_match(mid, **f)
    return db.get_match(u["id"], mid)


@app.post("/api/matches/{mid}/letter")
def rewrite_letter(mid: int, u: dict = Depends(require_user)):
    m = db.get_match(u["id"], mid)
    if not m:
        raise HTTPException(404)
    from .plans import count_letter, letter_allowance
    ok, why = letter_allowance(u)
    if not ok:
        raise HTTPException(402, "You've used today's AI letters. More tomorrow, or upgrade to Pro. You can still edit the letter yourself."
                            if why == "day" else "You've used this month's AI letters. Upgrade to Pro, or edit the letter yourself.")
    p = db.get_profile(u["id"])
    letter = draft_cover_letter(p["data"], p["cv_text"], m, client_for(u))
    count_letter(u)
    db.update_match(mid, cover_letter=letter)
    return {"cover_letter": letter}


class Ids(BaseModel):
    ids: List[int]


@app.post("/api/matches/approve")
def approve(body: Ids, u: dict = Depends(require_user)):
    n = 0
    for mid in body.ids[:50]:
        m = db.get_match(u["id"], mid)
        if not m:
            continue
        pipeline.ensure_letter(u, m)
        db.update_match(mid, status="approved", error=None)
        n += 1
    return {"approved": n}


@app.post("/api/matches/reject")
def reject(body: Ids, u: dict = Depends(require_user)):
    for mid in body.ids:
        if db.get_match(u["id"], mid):
            db.update_match(mid, status="rejected")
    return {"ok": True}


@app.post("/api/matches/retry")
def retry(body: Ids, u: dict = Depends(require_user)):
    for mid in body.ids:
        if db.get_match(u["id"], mid):
            db.update_match(mid, status="approved", error=None)
    return {"ok": True}


@app.get("/api/shots/{name}")
def shot(name: str, u: dict = Depends(require_user)):
    name = Path(name).name
    if not name.startswith(f"u{u['id']}_"):
        raise HTTPException(404)
    p = DATA_DIR / "screenshots" / name
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p)


# ================================================================== ads (public read, counted)
def ad_public(ad: Optional[dict]) -> Optional[dict]:
    if not ad:
        return None
    return {"id": ad["id"], "product": ad["product"], "title": ad["title"], "body": ad["body"], "cta": ad["cta"] or "Learn more",
            "image": ad["image"], "href": f"/go/ad/{ad['id']}"}


@app.get("/api/ads/{placement}")
def ads(placement: str, request: Request):
    if placement not in db.PLACEMENTS:
        raise HTTPException(404)
    u = current_user(request)
    return {"ad": ad_public(db.pick_ad(placement, db.current_consents(u["id"]) if u else {}))}


@app.get("/go/ad/{ad_id}")
def ad_go(ad_id: int):
    ad = db.ad_click(ad_id)
    if not ad or urlparse(ad["link_url"]).scheme not in ("http", "https"):
        raise HTTPException(404)
    return RedirectResponse(ad["link_url"], 302)


@app.get("/ads-img/{name}")
def ad_image(name: str):
    p = DATA_DIR / "ads" / Path(name).name
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, headers={"Cache-Control": "public, max-age=86400"})


def _plan_name(u: dict) -> str:
    from .plans import plan_of
    return plan_of(u)


def _plan_limits(u: dict) -> dict:
    from .plans import limits_for
    return limits_for(u)


# ================================================================== browser extension API
@app.get("/api/ext/me")
def ext_me(request: Request, u: dict = Depends(ext_user)):
    db.kv_set(f"ext_seen:{u['id']}", db.now())
    prof = db.get_profile(u["id"])
    cfg = load_config()
    return {"email": u["email"], "profile": prof["data"], "cv_name": prof["cv_name"], "has_cv": bool(prof["cv_path"]),
            "auto_submit_known_ats": cfg["apply"]["auto_submit_known_ats"],
            "applied_today": db.applied_today(u["id"]), "daily_limit": _plan_limits(u)["applications_per_day"],
            "queue": db.match_stats(u["id"])["approved"], "dashboard": base_url(request) + "/app"}


@app.get("/api/ext/cv")
def ext_cv(u: dict = Depends(ext_user)):
    prof = db.get_profile(u["id"])
    if not prof["cv_path"]:
        raise HTTPException(404, "Upload your CV first")
    return Response(read_cv(prof), media_type=ALLOWED.get(cv_ext(prof), "application/octet-stream"),
                    headers={"X-CV-Name": prof["cv_name"] or f"CV{cv_ext(prof)}"})


@app.post("/api/ext/claim")
def ext_claim(u: dict = Depends(ext_user)):
    db.kv_set(f"ext_seen:{u['id']}", db.now())
    db.release_stuck()
    if db.applied_today(u["id"]) >= _plan_limits(u)["applications_per_day"]:
        return {"match": None, "reason": "Daily application limit reached for your plan"}
    return {"match": db.claim_next(u["id"], exclude_types={"email"})}


class ExtResult(BaseModel):
    match_id: int
    status: str
    note: Optional[str] = None


@app.post("/api/ext/result")
def ext_result(r: ExtResult, u: dict = Depends(ext_user)):
    if r.status not in ("applied", "needs_you", "failed", "approved") or not db.get_match(u["id"], r.match_id):
        raise HTTPException(400, "bad result")
    db.update_match(r.match_id, status=r.status, error=(r.note or None),
                    **({"applied_at": db.now()} if r.status == "applied" else {}))
    return {"ok": True}


class ExtQuestion(BaseModel):
    question: str
    options: List[str] = []
    match_id: Optional[int] = None


@app.post("/api/ext/answer")
def ext_answer(q: ExtQuestion, u: dict = Depends(ext_user)):
    """Recurring form questions are answered once, saved to the profile and reused (no repeat AI calls).
    Users can review and edit saved answers on their Profile page."""
    p = db.get_profile(u["id"])
    answers = p["data"].get("answers") or {}
    key = answer_key(q.question)
    if key in answers:
        return {"answer": answers[key]["answer"], "cached": True}
    job = db.get_match(u["id"], q.match_id) if q.match_id else {}
    ans = answer_question(q.question[:500], p["data"], p["cv_text"], job or {}, q.options[:30], client_for(u))
    if ans and len(answers) < 300:
        answers[key] = {"question": q.question[:300], "answer": ans}
        p["data"]["answers"] = answers
        db.save_profile(u["id"], p["data"])
    return {"answer": ans, "cached": False}


def answer_key(question: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", question.lower().replace("*", "")).strip()[:160]


class SavedJob(BaseModel):
    url: str
    title: str
    company: str = ""
    location: str = ""
    description: str = ""


@app.post("/api/ext/save-job")
def ext_save_job(j: SavedJob, u: dict = Depends(ext_user)):
    if urlparse(j.url).scheme not in ("http", "https") or not j.title.strip():
        raise HTTPException(400, "Open a job page first")
    host = urlparse(j.url).netloc.replace("www.", "")
    job = make_job(f"saved:{host}"[:40], sha(j.url)[:20], j.title[:200], j.company[:120], j.url,
                   j.description[:20000], j.location[:120])
    job["added_by"] = u["id"]
    jid, _ = db.upsert_job(job)
    prof = db.get_profile(u["id"])
    ks, reasons = keyword_score(prof["data"], db.get_job(jid), {"locations": []})
    db.add_match(u["id"], jid, ks, reasons)
    m = [x for x in db.list_matches(u["id"], limit=1000) if x["job_id"] == jid][0]
    if m["status"] == "new":  # the user picked this job themselves: show it right away (letter written when opened)
        import json as _json

        from .skills import user_skill_set
        have = user_skill_set(prof["data"])
        missing = [sk for sk in _json.loads(db.get_job(jid).get("skills") or "[]") if sk not in have][:6]
        db.update_match(m["id"], status="ready", score=ks, missing_skills=missing)
    return {"match_id": m["id"]}


@app.post("/api/ext/screenshot")
def ext_screenshot(match_id: int = Form(...), file: UploadFile = File(...), u: dict = Depends(ext_user)):
    if not db.get_match(u["id"], match_id):
        raise HTTPException(404)
    raw = file.file.read(4 * 1024 * 1024)
    name = f"u{u['id']}_m{match_id}_{int(time.time())}.png"
    (DATA_DIR / "screenshots" / name).write_bytes(raw)
    return {"ok": True}


@app.get("/api/ext/ad")
def ext_ad(u: dict = Depends(ext_user)):
    return {"ad": ad_public(db.pick_ad("extension_popup", db.current_consents(u["id"])))}


# ================================================================== admin
@app.get("/api/admin/overview")
def admin_overview(a: dict = Depends(require_admin)):
    o = db.overview()
    o["talent_pool"] = len(db.users_with_consent("talent_pool"))
    o["marketing"] = len(db.users_with_consent("marketing"))
    o["runs"] = db.list_runs(None, 10)
    o["interest"] = db.interest_summary("cv_review") | {
        f"{'yes' if k == 'interested' else k}_target": v for k, v in (load_config().get("cv_review_trigger") or {"interested": 150, "active": 500}).items()}
    lim = load_config()["limits"]
    o["ai"] = {"today": db.ai_calls_global_today(), "cap": lim["ai_calls_global_per_day"],
               "per_user": lim["ai_calls_per_user_per_day"], "top_users": db.ai_top_users_today(),
               "history": db.ai_daily_history(), "own_key_users": db.count_own_key_users(),
               "batches": db.recent_batches(5), "batch_on": __import__("app.batch", fromlist=["available"]).available()}
    return o


@app.get("/api/admin/users")
def admin_users(q: str = "", a: dict = Depends(require_admin)):
    return db.list_users(q)


class UserPatch(BaseModel):
    disabled: Optional[bool] = None
    role: Optional[str] = None


@app.patch("/api/admin/users/{uid}")
def admin_patch_user(uid: int, body: UserPatch, request: Request, a: dict = Depends(require_admin)):
    f = {k: (int(v) if isinstance(v, bool) else v) for k, v in body.model_dump().items() if v is not None}
    if "role" in f and f["role"] not in ("user", "admin"):
        raise HTTPException(400)
    if uid == a["id"]:
        raise HTTPException(400, "You can't change your own account here")
    db.update_user(uid, **f)
    if f.get("disabled"):
        db.delete_user_sessions(uid)
    db.audit(a["id"], "update_user", uid, json.dumps(f), ip_of(request))
    return {"ok": True}


def talent_summary(uid: int) -> Optional[dict]:
    u = db.get_user(uid)
    prof = db.get_profile(uid)
    if not u or not prof["data"]:
        return None
    p = prof["data"]
    return {"user_id": uid, "display_name": u["display_name"] or (p.get("full_name") or "").split(" ")[0],
            "headline": p.get("headline"), "years_experience": p.get("years_experience"),
            "skills": p.get("skills", [])[:40], "titles": p.get("titles", [])[:5], "location": p.get("location") or u["country"],
            "open_to": p.get("open_to") or [], "availability": p.get("availability"), "expected_rate": p.get("expected_rate"),
            "languages": p.get("languages", []), "summary": p.get("summary"), "has_cv": bool(prof["cv_path"]),
            "updated_at": prof.get("updated_at"), "verified": bool(u["verified"]),
            "pipeline_status": db.latest_note_status(uid),
            "actively_applying": db.applied_today(uid) > 0 or db.match_stats(uid)["approved"] > 0,
            "preferences": _talent_prefs(uid)}


def _talent_prefs(uid: int) -> Optional[dict]:
    p = db.get_preferences(uid)
    if not p:
        return None
    sal = f"{p['salary_amount']:,.0f} {p['salary_currency']}/{'yr' if p['salary_period'] == 'yearly' else 'mo'}" if p["salary_amount"] else None
    return {"work_modes": p["work_modes"], "target_countries": p["target_countries"], "level": p["level"],
            "availability": p["availability"], "relocate": p["relocate"], "salary": sal, "desired_titles": p["desired_titles"]}


@app.get("/api/admin/talent")
def admin_talent(request: Request, skills: str = "", min_years: float = 0, location: str = "", open_to: str = "",
                 q: str = "", a: dict = Depends(require_admin)):
    want = [s.strip().lower() for s in skills.split(",") if s.strip()]
    out = []
    for uid in db.users_with_consent("talent_pool"):
        t = talent_summary(uid)
        if not t or not t["verified"]:
            continue
        sk = {s.lower() for s in t["skills"]}
        hay = json.dumps(t, ensure_ascii=False).lower()
        if want and not all(any(w in s for s in sk) for w in want):
            continue
        if min_years and (float(t["years_experience"] or 0) < min_years):
            continue
        if location and location.lower() not in (t["location"] or "").lower():
            continue
        if open_to and open_to not in (t["open_to"] or []):
            continue
        if q and q.lower() not in hay:
            continue
        t["match"] = sum(1 for w in want if any(w in s for s in sk))
        out.append(t)
    out.sort(key=lambda t: (-t["match"], -(float(t["years_experience"] or 0))))
    db.audit(a["id"], "talent_search", None, f"skills={skills} years={min_years} loc={location} open_to={open_to} q={q}",
             ip_of(request))
    return out


def _require_pool(uid: int) -> None:
    if not db.current_consents(uid).get("talent_pool"):
        raise HTTPException(403, "This person is not in the talent pool (consent withdrawn or never given)")


@app.get("/api/admin/talent/{uid}")
def admin_talent_one(uid: int, request: Request, a: dict = Depends(require_admin)):
    _require_pool(uid)
    t = talent_summary(uid)
    t["notes"] = db.list_notes(uid)
    db.audit(a["id"], "view_profile", uid, "", ip_of(request))
    return t


@app.post("/api/admin/talent/{uid}/reveal")
def admin_reveal(uid: int, request: Request, a: dict = Depends(require_admin)):
    _require_pool(uid)
    u, p = db.get_user(uid), db.get_profile(uid)["data"]
    db.audit(a["id"], "reveal_contact", uid, "", ip_of(request))
    return {"email": u["email"], "phone": p.get("phone"), "linkedin_url": p.get("linkedin_url"), "full_name": p.get("full_name")}


@app.get("/api/admin/talent/{uid}/cv")
def admin_cv(uid: int, request: Request, a: dict = Depends(require_admin)):
    _require_pool(uid)
    prof = db.get_profile(uid)
    if not prof["cv_path"]:
        raise HTTPException(404)
    db.audit(a["id"], "download_cv", uid, "", ip_of(request))
    return Response(read_cv(prof), media_type=ALLOWED.get(cv_ext(prof), "application/octet-stream"),
                    headers={"Content-Disposition": f'attachment; filename="talent_{uid}{cv_ext(prof)}"'})


class Note(BaseModel):
    status: str = "note"
    note: str = ""


@app.post("/api/admin/talent/{uid}/note")
def admin_note(uid: int, body: Note, request: Request, a: dict = Depends(require_admin)):
    _require_pool(uid)
    db.add_note(uid, a["id"], body.status[:30], body.note[:2000])
    db.audit(a["id"], "add_note", uid, body.status, ip_of(request))
    return {"ok": True}


class Contact(BaseModel):
    subject: str
    message: str


@app.post("/api/admin/talent/{uid}/contact")
def admin_contact(uid: int, body: Contact, request: Request, a: dict = Depends(require_admin)):
    _require_pool(uid)
    u = db.get_user(uid)
    footer = ("\n\n—\nYou're receiving this because you joined the Barmageyat talent pool on ApplyOver. "
              f"To leave it, open Settings at {base_url(request)}/app")
    ok = mailer.send(u["email"], body.subject[:150], body.message[:5000] + footer, reply_to=env("TALENT_REPLY_TO") or None,
                     from_name="Barmageyat Talent")
    db.add_note(uid, a["id"], "contacted", body.subject[:200])
    db.audit(a["id"], "contact", uid, body.subject[:200], ip_of(request))
    return {"sent": ok}


# ---- B2B outsourcing leads (public job listings only)
@app.get("/api/admin/leads")
def admin_leads(q: str = "", status: str = "", min_score: int = 0, remote_only: bool = False,
                a: dict = Depends(require_admin)):
    from . import leads as L
    rows = [L.public(x) for x in L.build_leads()]
    if q:
        rows = [r for r in rows if q.lower() in r["company"].lower() or any(q.lower() in s for s in r["top_skills"])]
    if status:
        rows = [r for r in rows if r["status"] == status]
    if remote_only:
        rows = [r for r in rows if r["remote_share"] > 0]
    rows = [r for r in rows if r["score"] >= min_score]
    pipeline_counts = Counter(r["status"] for r in rows)
    return {"leads": rows[:300], "total": len(rows), "statuses": L.STATUSES, "pipeline": pipeline_counts}


def _lead_or_404(key: str):
    from . import leads as L
    lead = next((x for x in L.build_leads() if x["key"] == key), None)
    if not lead:
        raise HTTPException(404, "Lead not found (no open public listings in the current window)")
    return lead


@app.get("/api/admin/leads/{key}")
def admin_lead(key: str, request: Request, a: dict = Depends(require_admin)):
    from . import leads as L
    return L.detail(_lead_or_404(key))


class LeadPatch(BaseModel):
    status: Optional[str] = None
    website: Optional[str] = None
    contact_channel: Optional[str] = None
    next_action: Optional[str] = None


@app.patch("/api/admin/leads/{key}")
def admin_lead_patch(key: str, body: LeadPatch, request: Request, a: dict = Depends(require_admin)):
    from . import leads as L
    lead = _lead_or_404(key)
    f = {k: (v or "")[:300] for k, v in body.model_dump().items() if v is not None}
    if "status" in f and f["status"] not in L.STATUSES:
        raise HTTPException(400, "bad status")
    db.save_lead(key, lead["company"], owner_id=a["id"], **f)
    if "status" in f:
        db.add_lead_note(key, a["id"], f["status"], "Status changed")
    db.audit(a["id"], "lead_update", None, f"{lead['company']}: {json.dumps(f)}", ip_of(request))
    return {"ok": True}


class LeadNote(BaseModel):
    note: str


@app.post("/api/admin/leads/{key}/note")
def admin_lead_note(key: str, body: LeadNote, a: dict = Depends(require_admin)):
    lead = _lead_or_404(key)
    db.save_lead(key, lead["company"])
    db.add_lead_note(key, a["id"], (db.get_lead(key) or {}).get("status") or "new", body.note[:2000])
    return {"ok": True}


@app.post("/api/admin/leads/{key}/pitch")
def admin_lead_pitch(key: str, a: dict = Depends(require_admin)):
    from . import leads as L
    return {"pitch": L.pitch(_lead_or_404(key), client_for(a))}


@app.get("/api/admin/leads.csv")
def admin_leads_csv(request: Request, a: dict = Depends(require_admin)):
    from . import leads as L
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["company", "score", "status", "open_roles", "max_days_open", "reposts", "remote_%", "regions",
                "top_skills", "talent_matches", "careers_url", "sources"])
    for x in L.build_leads():
        w.writerow([x["company"], x["score"], x["status"], x["open_roles"], x["max_days_open"], x["reposts"],
                    x["remote_share"], " ".join(x["regions"]), ", ".join(x["top_skills"]), x["talent_matches"],
                    x["careers_url"] or "", " ".join(x["sources"])])
    db.audit(a["id"], "export_leads", None, "", ip_of(request))
    return Response(buf.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="barmageyat-leads-{db.today()}.csv"'})


# ---- billing (admin)
@app.get("/api/admin/billing")
def admin_billing(a: dict = Depends(require_admin)):
    from . import billing, plans
    o = db.billing_overview()
    for s_ in o["subscriptions"]:
        s_["effective_plan"] = plans.plan_of(db.get_user(s_["user_id"])) if db.get_user(s_["user_id"]) else None
    counts = Counter(x["effective_plan"] for x in o["subscriptions"] if x["effective_plan"] and x["effective_plan"] != "free")
    o["paying_or_granted"] = dict(counts)
    o["conversion_pct"] = round(100 * sum(counts.values()) / o["users"], 1) if o["users"] else 0
    o["provider"] = billing.provider().name
    o["configured"] = getattr(billing.provider(), "configured", False)
    return o


class Grant(BaseModel):
    plan: str = "pro"
    days: int = 30
    note: str = ""


@app.post("/api/admin/users/{uid}/plan")
def admin_grant(uid: int, body: Grant, request: Request, a: dict = Depends(require_admin)):
    """Give a user a plan for free (partners, testers, promotions). Paid subscriptions are not touched."""
    from datetime import datetime, timedelta, timezone

    from . import plans
    if body.plan not in plans.plans() or not db.get_user(uid):
        raise HTTPException(400, "Unknown plan or user")
    cur = db.get_subscription(uid) or {}
    if cur.get("provider") not in (None, "manual") and cur.get("status") in plans.ACTIVE:
        raise HTTPException(400, "This user has an active paid subscription")
    end = (datetime.now(timezone.utc) + timedelta(days=max(1, min(body.days, 3650)))).isoformat(timespec="seconds")
    db.save_subscription(uid, provider="manual", plan=body.plan, status="granted", current_period_end=end,
                         granted_by=a["id"], note=body.note[:200], cancel_at_period_end=1)
    db.audit(a["id"], "grant_plan", uid, f"{body.plan} for {body.days} days: {body.note}", ip_of(request))
    return {"ok": True, "until": end}


@app.delete("/api/admin/users/{uid}/plan")
def admin_revoke(uid: int, request: Request, a: dict = Depends(require_admin)):
    cur = db.get_subscription(uid) or {}
    if cur.get("provider") != "manual":
        raise HTTPException(400, "Only manually granted plans can be revoked here — paid ones are managed in Paddle")
    db.save_subscription(uid, status="revoked", current_period_end=db.now())
    db.audit(a["id"], "revoke_plan", uid, "", ip_of(request))
    return {"ok": True}


# ---- internal analytics (aggregates only)
@app.get("/api/admin/analytics")
def admin_analytics(country: str = "", family: str = "", level: str = "", mode: str = "", days: int = 0,
                    a: dict = Depends(require_admin)):
    from . import analytics
    return {"data": analytics.build(country, family, level, mode, days), "filters": analytics.filter_options()}


@app.get("/api/admin/analytics.csv")
def admin_analytics_csv(request: Request, country: str = "", family: str = "", level: str = "", mode: str = "",
                        days: int = 0, a: dict = Depends(require_admin)):
    from . import analytics
    data = analytics.build(country, family, level, mode, days)
    db.audit(a["id"], "export_analytics", None, f"country={country} family={family} level={level} mode={mode} days={days}",
             ip_of(request))
    return Response(analytics.to_csv(data).encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="applyover-analytics-{db.today()}.csv"'})


# ---- ads manager
class AdIn(BaseModel):
    product: Optional[str] = ""
    title: str
    body: Optional[str] = ""
    image: Optional[str] = ""
    link_url: str
    cta: Optional[str] = "Learn more"
    placement: str = "dashboard_banner"
    audience: str = "all"
    active: bool = True
    weight: Optional[int] = 1
    starts_at: Optional[str] = ""
    ends_at: Optional[str] = ""


def _check_ad(ad: AdIn) -> dict:
    if ad.placement not in db.PLACEMENTS:
        raise HTTPException(400, "Unknown placement")
    if ad.audience not in ("all", "talent_pool", "marketing"):
        raise HTTPException(400, "Unknown audience")
    if urlparse(ad.link_url).scheme not in ("http", "https"):
        raise HTTPException(400, "Link must start with https://")
    d = {k: ("" if v is None else v) for k, v in ad.model_dump().items()}
    d["active"] = int(d["active"])
    d["weight"] = d["weight"] or 1
    d["weight"] = max(1, min(100, d["weight"]))
    return d


@app.get("/api/admin/ads")
def admin_ads(a: dict = Depends(require_admin)):
    return {"ads": db.list_ads(), "placements": db.PLACEMENTS}


@app.post("/api/admin/ads")
def admin_ad_create(ad: AdIn, request: Request, a: dict = Depends(require_admin)):
    aid = db.save_ad(_check_ad(ad))
    db.audit(a["id"], "ad_create", None, f"{aid} {ad.title}", ip_of(request))
    return {"id": aid}


@app.put("/api/admin/ads/{aid}")
def admin_ad_update(aid: int, ad: AdIn, request: Request, a: dict = Depends(require_admin)):
    db.save_ad(_check_ad(ad), aid)
    db.audit(a["id"], "ad_update", None, f"{aid} {ad.title}", ip_of(request))
    return {"ok": True}


@app.delete("/api/admin/ads/{aid}")
def admin_ad_delete(aid: int, request: Request, a: dict = Depends(require_admin)):
    db.delete_ad(aid)
    db.audit(a["id"], "ad_delete", None, str(aid), ip_of(request))
    return {"ok": True}


@app.post("/api/admin/ads/image")
def admin_ad_image(file: UploadFile = File(...), a: dict = Depends(require_admin)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
        raise HTTPException(400, "Use PNG, JPG, WEBP or GIF")
    raw = file.file.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise HTTPException(400, "Image must be under 2 MB")
    name = f"ad_{new_token(8)}{ext}"
    (DATA_DIR / "ads" / name).write_bytes(raw)
    return {"image": f"/ads-img/{name}"}


# ---- audience (marketing-consented users only)
@app.get("/api/admin/audience.csv")
def admin_audience(request: Request, purpose: str = "marketing", a: dict = Depends(require_admin)):
    if purpose not in ("marketing", "talent_pool"):
        raise HTTPException(400)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["email", "name", "country", "headline", "top_skills", "unsubscribe_url"])
    n = 0
    for uid in db.users_with_consent(purpose):
        u, p = db.get_user(uid), db.get_profile(uid)["data"]
        unsub = f"{base_url(request)}/unsubscribe?t={sign('unsub', str(uid))}" if purpose == "marketing" else ""
        w.writerow([u["email"], u["display_name"] or p.get("full_name", ""), u["country"] or p.get("location", ""),
                    p.get("headline", ""), ", ".join((p.get("skills") or [])[:8]), unsub])
        n += 1
    db.audit(a["id"], "export_audience", None, f"{purpose}: {n} rows", ip_of(request))
    return Response(buf.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="applyover-{purpose}-{db.today()}.csv"'})


@app.get("/api/admin/audit")
def admin_audit(a: dict = Depends(require_admin)):
    return db.list_audit()


@app.post("/api/admin/run/{task}")
def admin_run(task: str, request: Request, a: dict = Depends(require_admin)):
    if task not in ("search", "score", "collect", "email", "all"):
        raise HTTPException(400)
    spawn(task)
    db.audit(a["id"], "run_task", None, task, ip_of(request))
    return {"started": True}
