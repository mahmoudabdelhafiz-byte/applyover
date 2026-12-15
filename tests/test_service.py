"""Multi-user service tests: accounts, consent, encryption, pipeline, extension API, talent pool, ads, deletion."""
import glob
import os

from fastapi.testclient import TestClient

import tests.test_core as core  # noqa: F401  (sets env vars + temp dirs first)
from app import db, pipeline
from app.main import app
from app.security import sign
from app.sources.base import make_job

CV = core.CV


def client():
    return TestClient(app)


def register(c, email, talent=False, marketing=False):
    import app.main as m
    m._hits.clear()  # tests register many users from one "IP"
    r = c.post("/api/auth/register", json={"email": email, "password": "password1", "display_name": email.split("@")[0],
                                           "consents": {"service": True, "talent_pool": talent, "marketing": marketing}})
    assert r.status_code == 200, r.text
    return db.get_user_by_email(email)["id"]


def test_register_requires_service_consent_and_logs_every_choice():
    c = client()
    r = c.post("/api/auth/register", json={"email": "no@x.com", "password": "password1", "consents": {"talent_pool": True}})
    assert r.status_code == 400
    uid = register(c, "alice@x.com", talent=True, marketing=False)
    hist = db.consent_history(uid)
    assert {(h["purpose"], h["granted"]) for h in hist} == {("service", 1), ("talent_pool", 1), ("marketing", 0)}
    assert all(h["version"] for h in hist)
    assert c.get("/api/me").json()["consents"] == {"service": True, "talent_pool": True, "marketing": False}
    # wrong password, logout, login
    c.post("/api/auth/logout")
    assert c.get("/api/me").status_code == 401
    assert c.post("/api/auth/login", json={"email": "alice@x.com", "password": "nope"}).status_code == 401
    assert c.post("/api/auth/login", json={"email": "alice@x.com", "password": "password1"}).status_code == 200


def test_cv_encrypted_and_isolated_between_users():
    a, b = client(), client()
    ua = register(a, "cv-a@x.com")
    register(b, "cv-b@x.com")
    assert a.post("/api/me/cv", files={"file": ("cv.txt", CV.encode(), "text/plain")}).status_code == 200
    stored = glob.glob(os.path.join(os.environ["DATA_DIR"], "cv", f"u{ua}_*"))[0]
    raw = open(stored, "rb").read()
    assert b"Navis" not in raw and b"applicant@example.com" not in raw          # encrypted file
    with db.tx() as conn:
        enc = conn.execute("SELECT cv_text_enc FROM profiles WHERE user_id=?", (ua,)).fetchone()[0]
    assert "Navis" not in enc                                                    # encrypted text
    assert a.get("/api/me/cv").content.startswith(b"Sample")                     # owner can download
    assert b.get("/api/me/profile").json() == {}                                 # other user sees nothing


def test_pipeline_match_score_and_user_isolation():
    c = client()
    uid = register(c, "pipe@x.com")
    c.post("/api/me/cv", files={"file": ("cv.txt", CV.encode(), "text/plain")})
    good = make_job("remotive", "p1", "IT Automation Manager", "Port Co", "https://boards.greenhouse.io/x/jobs/1",
                    "Navis N4, EDI, SQL Server, OCR, RTLS, automation, team leadership", "Jeddah, Saudi Arabia")
    bad = make_job("remotive", "p2", "Pastry Chef", "Bakery", "https://e.com/2", "bread", "Paris")
    gid, _ = db.upsert_job(good)
    bid, _ = db.upsert_job(bad)
    pipeline.match_user(uid)
    matched = {m["job_id"] for m in db.list_matches(uid, limit=1000)}
    assert gid in matched and bid not in matched             # prefilter drops the chef
    pipeline.score_user(uid, 100, pipeline.load_config())
    m = [x for x in c.get("/api/matches?status=ready").json() if x["job_id"] == gid]
    assert len(m) == 1 and m[0]["title"] == "IT Automation Manager"
    full = c.get(f"/api/matches/{m[0]['id']}").json()
    assert "Sample" in full["cover_letter"] or full["cover_letter"]
    other = client()
    register(other, "other@x.com")
    assert other.get(f"/api/matches/{m[0]['id']}").status_code == 404   # can't read someone else's match


def test_extension_api_claim_answer_result_and_save_job():
    c = client()
    uid = register(c, "ext@x.com")
    c.post("/api/me/cv", files={"file": ("cv.txt", CV.encode(), "text/plain")})
    tok = c.post("/api/me/ext-token").json()["token"]
    H = {"X-Ext-Token": tok}
    e = client()
    assert e.get("/api/ext/me").status_code == 401
    assert e.get("/api/ext/me", headers=H).json()["has_cv"]
    assert e.get("/api/ext/cv", headers=H).content.startswith(b"Sample")
    # save a job from any page -> ready match with a letter
    r = e.post("/api/ext/save-job", headers=H, json={"url": "https://www.bayt.com/en/saudi-arabia/jobs/it-manager-123/",
                                                     "title": "IT Manager", "company": "Gulf Co", "location": "Jeddah",
                                                     "description": "Navis N4, SQL Server, EDI, team leadership"})
    mid = r.json()["match_id"]
    m = c.get(f"/api/matches/{mid}").json()
    assert m["status"] == "ready" and m["cover_letter"] and m["source"].startswith("saved:")
    c.post("/api/matches/approve", json={"ids": [mid]})
    claimed = e.post("/api/ext/claim", headers=H).json()["match"]
    assert claimed["id"] == mid and claimed["cover_letter"]
    assert e.post("/api/ext/claim", headers=H).json()["match"] is None
    assert e.post("/api/ext/answer", headers=H, json={"question": "Years?", "match_id": mid}).json()["answer"] is None
    e.post("/api/ext/result", headers=H, json={"match_id": mid, "status": "applied"})
    assert c.get("/api/me/stats").json()["applied"] == 1
    # a regenerated token disconnects the old one
    c.post("/api/me/ext-token")
    assert e.get("/api/ext/me", headers=H).status_code == 401
    # saved jobs stay private to the user who saved them
    other = register(client(), "nosee@x.com")
    assert all(j["added_by"] in (None, other) for j in db.recent_jobs_unmatched(other, 30))


def make_admin(email="boss@x.com"):
    c = client()
    uid = register(c, email)
    db.update_user(uid, role="admin")
    return c, uid


def test_talent_pool_only_consented_and_audited():
    c1, c2 = client(), client()
    yes = register(c1, "pool-yes@x.com", talent=True)
    no = register(c2, "pool-no@x.com", talent=False)
    for c in (c1, c2):
        c.post("/api/me/cv", files={"file": ("cv.txt", CV.encode(), "text/plain")})
    admin, aid = make_admin()
    rows = admin.get("/api/admin/talent?skills=navis,sql server&min_years=10").json()
    ids = {r["user_id"] for r in rows}
    assert yes in ids and no not in ids
    assert "email" not in rows[0]                                   # contact details hidden until revealed
    assert admin.get(f"/api/admin/talent/{no}").status_code == 403
    assert admin.post(f"/api/admin/talent/{yes}/reveal").json()["email"] == "pool-yes@x.com"
    assert admin.get(f"/api/admin/talent/{yes}/cv").content.startswith(b"Sample")
    admin.post(f"/api/admin/talent/{yes}/note", json={"status": "shortlisted", "note": "Customer A"})
    actions = [a["action"] for a in db.list_audit() if a["admin_id"] == aid]
    for act in ("talent_search", "reveal_contact", "download_cv", "add_note"):
        assert act in actions
    # withdrawing consent removes them immediately
    c1.put("/api/me/consents", json={"talent_pool": False})
    assert yes not in {r["user_id"] for r in admin.get("/api/admin/talent").json()}
    assert admin.post(f"/api/admin/talent/{yes}/reveal").status_code == 403
    # non-admins are blocked
    assert c1.get("/api/admin/overview").status_code == 403


def test_ads_manager_serving_and_click_tracking():
    admin, _ = make_admin("ads@x.com")
    r = admin.post("/api/admin/ads", json={"product": "CardIQ", "title": "Digital business cards", "body": "Share in one tap",
                                           "link_url": "https://cardiq.example.com", "placement": "dashboard_banner"})
    aid = r.json()["id"]
    assert admin.post("/api/admin/ads", json={"title": "x", "link_url": "javascript:alert(1)"}).status_code == 400
    mk = admin.post("/api/admin/ads", json={"title": "For opted-in only", "link_url": "https://t.example.com",
                                            "placement": "job_panel", "audience": "marketing"}).json()["id"]
    user = client()
    register(user, "viewer@x.com", marketing=False)
    ad = user.get("/api/ads/dashboard_banner").json()["ad"]
    assert ad["title"] == "Digital business cards" and ad["href"] == f"/go/ad/{aid}"
    assert user.get("/api/ads/job_panel").json()["ad"] is None          # audience=marketing, user didn't opt in
    go = user.get(ad["href"], follow_redirects=False)
    assert go.status_code == 302 and go.headers["location"] == "https://cardiq.example.com"
    a = [x for x in admin.get("/api/admin/ads").json()["ads"] if x["id"] == aid][0]
    assert a["impressions"] >= 1 and a["clicks"] == 1
    # pause -> not served; edit with nulls from the table works
    admin.put(f"/api/admin/ads/{aid}", json={**a, "active": False})
    assert user.get("/api/ads/dashboard_banner").json()["ad"] is None
    admin.delete(f"/api/admin/ads/{mk}")
    assert client().get("/api/ads/not_a_place").status_code == 404


def test_audience_export_and_unsubscribe():
    m = client()
    uid = register(m, "news@x.com", marketing=True)
    admin, _ = make_admin("mkt@x.com")
    csv_text = admin.get("/api/admin/audience.csv?purpose=marketing").content.decode("utf-8-sig")
    assert "news@x.com" in csv_text and "/unsubscribe?t=" in csv_text
    assert "pool-no@x.com" not in csv_text
    r = client().get(f"/unsubscribe?t={sign('unsub', str(uid))}")
    assert r.status_code == 200 and db.current_consents(uid)["marketing"] is False
    assert client().get("/unsubscribe?t=forged").status_code == 400


def test_export_and_delete_account():
    c = client()
    uid = register(c, "bye@x.com", talent=True)
    c.post("/api/me/cv", files={"file": ("cv.txt", CV.encode(), "text/plain")})
    data = c.get("/api/me/export").json()
    assert data["account"]["email"] == "bye@x.com" and "Navis" in data["cv_text"] and len(data["consent_history"]) == 3
    assert c.post("/api/me/delete", json={"password": "wrong"}).status_code == 400
    assert c.post("/api/me/delete", json={"password": "password1"}).status_code == 200
    assert db.get_user(uid) is None and db.consent_history(uid) == [] and db.get_profile(uid)["cv_path"] is None
    assert not glob.glob(os.path.join(os.environ["DATA_DIR"], "cv", f"u{uid}_*"))
    assert c.get("/api/me").status_code == 401


def test_ai_quota_and_own_key_encrypted():
    c = client()
    uid = register(c, "quota@x.com")
    free_calls = pipeline.load_config()["plans"]["free"]["limits"]["ai_calls_per_day"]
    assert c.get("/api/me").json()["ai_left_today"] == free_calls
    db.ai_incr(uid, 5)
    assert c.get("/api/me").json()["ai_left_today"] == free_calls - 5
    c.put("/api/me/ai", json={"provider": "gemini", "api_key": "AIzaSy-very-secret-key"})
    u = db.get_user(uid)
    assert "very-secret" not in (u["llm_key_enc"] or "") and c.get("/api/me").json()["own_ai"]


def test_cron_email_marks_needs_you_without_smtp():
    from cli import send_emails
    c = client()
    uid = register(c, "mail@x.com")
    c.post("/api/me/cv", files={"file": ("cv.txt", CV.encode(), "text/plain")})
    jid, _ = db.upsert_job(make_job("x", "m1", "Ops Manager", "Co", "https://site/job", "Please send your CV to jobs@co.com"))
    db.add_match(uid, jid, 50, [])
    mid = [m for m in db.list_matches(uid) if m["job_id"] == jid][0]["id"]
    db.update_match(mid, status="approved", cover_letter="Hi")
    send_emails()
    m = db.get_match(uid, mid)
    assert m["status"] == "needs_you" and "email" in m["error"].lower()


def test_pages_and_passenger_entry():
    import io

    import passenger_wsgi
    c = client()
    for p in ("/", "/login", "/register", "/privacy", "/terms", "/static/style.css"):
        assert c.get(p).status_code == 200, p
    assert c.get("/app", follow_redirects=False).status_code == 303
    out = {}
    env = {"REQUEST_METHOD": "GET", "PATH_INFO": "/", "SERVER_NAME": "x", "SERVER_PORT": "80", "wsgi.input": io.BytesIO(),
           "wsgi.url_scheme": "http", "QUERY_STRING": "", "SERVER_PROTOCOL": "HTTP/1.1"}
    body = b"".join(passenger_wsgi.application(env, lambda s, h, e=None: out.setdefault("s", s)))
    assert out["s"].startswith("200") and b"ApplyOver" in body


def test_extension_info_and_revoke(monkeypatch):
    monkeypatch.setenv("EXTENSION_IDS", "abcdefghijklmnopabcdefghijklmnop")
    c = client()
    register(c, "ext-info@x.com")
    me = c.get("/api/me").json()
    assert me["extension"]["ids"] == ["abcdefghijklmnopabcdefghijklmnop"] and me["extension"]["zip"].endswith(".zip")
    tok = c.post("/api/me/ext-token").json()["token"]
    assert c.get("/api/ext/me", headers={"X-Ext-Token": tok}).status_code == 200
    assert c.delete("/api/me/ext-token").json() == {"ok": True}
    assert c.get("/api/ext/me", headers={"X-Ext-Token": tok}).status_code in (401, 403)
    assert c.get("/api/me").json()["extension_connected"] is False
