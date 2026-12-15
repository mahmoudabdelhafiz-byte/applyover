"""Job-preferences questionnaire + internal analytics (aggregates, small groups hidden, admin only)."""
import tests.test_core as core  # noqa: F401
from app import analytics, db
from tests.test_service import CV, client, make_admin, register

BASE = {"desired_titles": ["DevOps Engineer"], "level": "senior", "work_modes": ["remote", "hybrid"],
        "employment_types": ["full-time"], "target_countries": ["Saudi Arabia", "United Arab Emirates"],
        "current_country": "Egypt", "salary_amount": 30000, "salary_currency": "SAR", "salary_period": "monthly",
        "availability": "1m", "relocate": "yes"}


def test_questionnaire_validates_saves_and_drives_search():
    c = client()
    uid = register(c, "q1@x.com")
    c.post("/api/me/cv", files={"file": ("cv.txt", CV.encode(), "text/plain")})
    assert c.get("/api/me").json()["has_preferences"] is False
    assert c.put("/api/me/preferences", json={**BASE, "work_modes": []}).status_code == 400
    assert c.put("/api/me/preferences", json={**BASE, "salary_currency": ""}).status_code == 400
    assert c.put("/api/me/preferences", json={**BASE, "work_modes": ["teleport"], "desired_titles": []}).status_code == 400
    assert c.put("/api/me/preferences", json=BASE).status_code == 200
    p = db.get_preferences(uid)
    assert p["role_family"] == "DevOps & Cloud" and p["salary_usd_month"] == 8001.0
    prof = c.get("/api/me/profile").json()
    assert prof["search_titles"][0] == "DevOps Engineer"
    assert prof["search_locations"] == ["Saudi Arabia", "United Arab Emirates", "Remote"]
    assert prof["expected_salary"] == "30,000 SAR per month" and prof["willing_to_relocate"] == "Yes"
    q = c.get("/api/questionnaire").json()
    assert q["answers"]["level"] == "senior" and "SAR" in q["options"]["currencies"]


def test_analytics_aggregates_hides_small_groups_and_is_admin_only():
    users = []
    for i in range(7):  # 7 senior DevOps wanting KSA, salaries 20k..32k SAR
        c = client()
        register(c, f"dev{i}@x.com")
        c.put("/api/me/preferences", json={**BASE, "salary_amount": 20000 + 2000 * i})
        users.append(c)
    for i in range(2):  # 2 designers in Kuwait -> below the group size
        c = client()
        register(c, f"design{i}@x.com")
        c.put("/api/me/preferences", json={**BASE, "desired_titles": ["UX Designer"], "target_countries": ["Kuwait"],
                                           "work_modes": ["onsite"], "salary_amount": 2000, "salary_currency": "KWD"})
    d = analytics.build()
    assert d["n"] >= 9 and d["kpis"]["respondents"] == d["n"]
    fam = {r["group"]: r for r in d["salary_by_family_level"]}
    devops = fam["DevOps & Cloud · Senior (6–10 yrs)"]
    assert devops["n"] >= 7 and devops["median"] is not None
    assert "UI/UX & Design · Senior (6–10 yrs)" not in fam              # small group: not shown at all
    assert any(r.get("hidden") for r in d["salary_by_family_level"])     # ...only counted as "hidden"
    assert "Kuwait" not in {r["group"] for r in d["salary_by_country"]}
    assert {r["group"] for r in d["salary_by_family"]} >= {"DevOps & Cloud"}
    assert all(t["n"] >= 5 for t in d["titles"]) and all(f["n"] >= 5 for f in d["flows"])
    # narrowing filters below the group size returns no figures at all
    small = analytics.build(country="Kuwait")
    assert small["suppressed"] and "kpis" not in small
    # never exposes individual rows / ids / emails
    blob = str(d)
    assert "dev0@x.com" not in blob and "user_id" not in blob
    # admin only + audited export
    assert users[0].get("/api/admin/analytics").status_code == 403
    admin, aid = make_admin("analyst@x.com")
    r = admin.get("/api/admin/analytics?mode=remote").json()
    assert r["data"]["kpis"]["remote_pct"] == 100 and "Saudi Arabia" in r["filters"]["countries"]
    csv_text = admin.get("/api/admin/analytics.csv").content.decode("utf-8-sig")
    assert "salary_by_family_level" in csv_text and "suppressed" in csv_text
    assert any(a["action"] == "export_analytics" and a["admin_id"] == aid for a in db.list_audit())


def test_preferences_removed_with_account_and_shown_to_talent_pool():
    c = client()
    uid = register(c, "pref-pool@x.com", talent=True)
    c.post("/api/me/cv", files={"file": ("cv.txt", CV.encode(), "text/plain")})
    c.put("/api/me/preferences", json=BASE)
    admin, _ = make_admin("pool-admin@x.com")
    t = admin.get(f"/api/admin/talent/{uid}").json()
    assert t["preferences"]["salary"] == "30,000 SAR/mo" and "remote" in t["preferences"]["work_modes"]
    c.post("/api/me/delete", json={"password": "password1"})
    assert db.get_preferences(uid) is None
