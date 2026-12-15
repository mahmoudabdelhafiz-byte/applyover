"""B2B leads: public listings only, scoring, talent fit, pipeline, exclusions, admin-only."""
import tests.test_core as core  # noqa: F401
from app import db, leads
from app.sources.base import make_job
from tests.test_service import CV, client, make_admin, register


def add(source, ext, title, company, desc, loc="Remote", **kw):
    j = make_job(source, ext, title, company, f"https://boards.greenhouse.io/{company.split()[0].lower()}/jobs/{ext}", desc, loc)
    j.update(kw)
    return db.upsert_job(j)[0]


def test_company_key_normalises_names():
    assert leads.company_key("Nimbus Cloud Ltd.") == leads.company_key("nimbus cloud LLC") == "nimbus-cloud"


def test_leads_scoring_public_only_and_talent_fit():
    # a talent-pool candidate with .NET skills (opted in + verified)
    c = client()
    cand = register(c, "dotnet-pool@x.com", talent=True)
    c.post("/api/me/cv", files={"file": ("cv.txt", (CV + "\nC#, .NET, ASP.NET, Azure, SQL Server").encode(), "text/plain")})
    # company A: 4 remote .NET roles in Dubai, one re-posted
    for i in range(4):
        add("greenhouse", f"nim{i}", f"Senior .NET Developer {i}", "Nimbus Cloud Ltd", "C#, .NET, ASP.NET, Azure, SQL Server",
            "Dubai, UAE", remote=1)
    add("greenhouse", "nim-repost", "Senior .NET Developer 0", "Nimbus Cloud LLC", "C#, .NET", "Dubai, UAE", remote=1)
    # company B: one on-site role elsewhere
    add("greenhouse", "bak1", "Pastry Chef", "Bakery Co", "bread", "Paris")
    # a job a USER saved (private) must never become a lead
    secret = make_job("saved:bayt.com", "s1", "IT Manager", "Secret Corp", "https://bayt.com/x", "ITIL", "Riyadh")
    secret["added_by"] = cand
    db.upsert_job(secret)

    all_leads = {l["key"]: l for l in leads.build_leads()}
    assert "secret-corp" not in all_leads
    a, b = all_leads["nimbus-cloud"], all_leads["bakery"]
    assert a["open_roles"] == 4 and a["reposts"] == 1 and a["regions"] == ["gulf"] and a["remote_share"] == 100
    assert a["talent_matches"] >= 1 and a["score"] > b["score"]
    assert a["careers_url"] == "https://boards.greenhouse.io/nimbus"
    d = leads.detail(a)
    assert any(t["user_id"] == cand for t in d["talent"]) and "email" not in str(d["talent"])
    # withdrawing pool consent removes the candidate from lead matching
    c.put("/api/me/consents", json={"talent_pool": False})
    assert all(t["user_id"] != cand for t in leads.detail(next(l for l in leads.build_leads() if l["key"] == "nimbus-cloud"))["talent"])


def test_excluded_sources(monkeypatch):
    add("remotive", "rx1", "Data Engineer", "Feedonly Inc", "Python, Spark, AWS")
    assert any(l["key"] == "feedonly" for l in leads.build_leads())
    real = leads.load_config
    monkeypatch.setattr(leads, "load_config", lambda: {**real(), "leads": {"excluded_sources": ["remotive"]}})
    assert not any(l["key"] == "feedonly" for l in leads.build_leads())


def test_leads_api_pipeline_pitch_export_and_admin_only():
    add("greenhouse", "pipe1", "DevOps Engineer", "Pipeline Labs", "Kubernetes, Terraform, AWS", "London, UK", remote=1)
    user = client()
    register(user, "not-admin-leads@x.com")
    assert user.get("/api/admin/leads").status_code == 403
    admin, aid = make_admin("sales@x.com")
    r = admin.get("/api/admin/leads?q=pipeline").json()
    assert r["leads"][0]["company"] == "Pipeline Labs"
    assert admin.patch("/api/admin/leads/pipeline-labs", json={"status": "flying"}).status_code == 400
    admin.patch("/api/admin/leads/pipeline-labs", json={"status": "contacted", "website": "https://pipelinelabs.example",
                                                         "next_action": "2026-12-20"})
    admin.post("/api/admin/leads/pipeline-labs/note", json={"note": "Intro sent via contact form"})
    d = admin.get("/api/admin/leads/pipeline-labs").json()
    assert d["status"] == "contacted" and d["website"] == "https://pipelinelabs.example"
    assert any(n["note"] == "Intro sent via contact form" for n in d["notes"])
    assert admin.get("/api/admin/leads?status=contacted").json()["pipeline"]["contacted"] >= 1
    pitch = admin.post("/api/admin/leads/pipeline-labs/pitch").json()["pitch"]
    assert "Pipeline Labs" in pitch and "Barmageyat" in pitch          # template fallback when no AI is configured
    csv_text = admin.get("/api/admin/leads.csv").content.decode("utf-8-sig")
    assert "Pipeline Labs" in csv_text
    actions = [x["action"] for x in db.list_audit() if x["admin_id"] == aid]
    assert "lead_update" in actions and "export_leads" in actions
    assert admin.get("/api/admin/leads/no-such-company").status_code == 404
