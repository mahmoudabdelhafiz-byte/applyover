"""AI cost controls + CV check / gap analysis (rule-based)."""
import json

import tests.test_core as core  # noqa: F401  (env first)
from app import db, llm, pipeline
from app.insights import cv_check
from app.skills import canonical, extract_skills
from app.sources.base import make_job
from tests.test_service import CV, client, register


class FakeLLM(llm.LLM):
    """Counts calls instead of hitting a provider."""
    calls = 0

    def __init__(self, *a, **k):
        super().__init__("http://localhost:1/v1", "x", "fake")

    def chat(self, prompt, **kw):
        FakeLLM.calls += 1
        if "Return JSON" in prompt:
            return json.dumps({"score": 88, "reasons": ["AI says strong fit"], "missing": ["kubernetes"]})
        if "cover letter" in prompt.lower():
            return "Dear team, AI letter."
        return "UNKNOWN"


def seed_jobs(uid, n, desc="Navis N4, EDI, SQL Server, automation, Kubernetes, Terraform, AWS"):
    for i in range(n):
        jid, _ = db.upsert_job(make_job("remotive", f"c{uid}-{i}", f"IT Automation Manager {i}", f"Co{i}",
                                        f"https://boards.greenhouse.io/x/jobs/{uid}{i}", desc, "Jeddah, Saudi Arabia"))
        db.add_match(uid, jid, 60 + i, ["kw"])


def test_skill_extraction_once_per_job_and_aliases():
    assert set(extract_skills("We use K8s, MS SQL and C# on .NET Core")) >= {"kubernetes", "sql server", "c#", ".net"}
    assert "java" not in extract_skills("JavaScript and TypeScript")
    assert canonical("K8s") == "kubernetes" and canonical("Navis") == "navis n4"
    jid, _ = db.upsert_job(make_job("x", "sk1", "DevOps", "A", "https://a/sk1", "Terraform and AWS", "Remote"))
    assert set(json.loads(db.get_job(jid)["skills"])) >= {"terraform", "aws"}


def test_scoring_limits_ai_and_writes_no_letters(monkeypatch):
    c = client()
    uid = register(c, "cost@x.com")
    c.post("/api/me/cv", files={"file": ("cv.txt", CV.encode(), "text/plain")})
    seed_jobs(uid, 14)
    FakeLLM.calls = 0
    monkeypatch.setattr(pipeline, "client_for", lambda u: FakeLLM())
    cfg = pipeline.load_config()
    out = pipeline.score_user(uid, 50, cfg)
    assert out["scored"] == 14
    free_cap = cfg["plans"]["free"]["limits"]["ai_scores_per_day"]
    assert out["ai"] == free_cap == FakeLLM.calls                  # capped per user per day by their plan
    ms = db.list_matches(uid, limit=100)
    assert all(not m["cover_letter"] for m in ms)                  # no letters written during scoring
    assert all(m["missing_skills"] for m in ms)                    # free gaps for every match
    # a second run the same day spends nothing more on AI
    seed_jobs(uid + 1000, 0)
    db.update_match(ms[0]["id"], status="new")
    pipeline.score_user(uid, 50, cfg)
    assert FakeLLM.calls == free_cap
    # letter is written once, when the user opens the job
    monkeypatch.setattr(pipeline, "client_for", lambda u: FakeLLM())
    ready = c.get("/api/matches?status=ready").json()[0]
    before = FakeLLM.calls
    assert c.get(f"/api/matches/{ready['id']}").json()["cover_letter"] == "Dear team, AI letter."
    c.get(f"/api/matches/{ready['id']}")
    assert FakeLLM.calls == before + 1


def test_global_cap_and_user_quota_disable_shared_ai(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:1/v1")
    monkeypatch.setenv("LLM_MODEL", "m")
    q = llm.QuotaLLM(424242, 5)
    assert q.enabled
    db.ai_incr(424242, 5)
    assert not q.enabled                                           # per-user quota used up
    q2 = llm.QuotaLLM(434343, 5)
    cap = pipeline.load_config()["limits"]["ai_calls_global_per_day"]
    db.ai_incr(999999, cap)
    assert not q2.enabled                                          # global safety cap reached
    with db.tx() as conn:
        conn.execute("DELETE FROM ai_usage WHERE user_id IN (424242, 434343, 999999)")


def test_provider_fallback(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "https://primary.example/v1")
    monkeypatch.setenv("LLM_MODEL", "a")
    monkeypatch.setenv("LLM_API_KEY", "k1")
    monkeypatch.setenv("LLM_FALLBACK_BASE_URL", "https://fallback.example/v1")
    monkeypatch.setenv("LLM_FALLBACK_MODEL", "b")
    monkeypatch.setenv("LLM_FALLBACK_API_KEY", "k2")
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    hits = []

    class R:
        def __init__(self, code, text=""):
            self.status_code, self._t = code, text

        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": self._t}}]}

    def fake_post(url, **kw):
        hits.append(url)
        return R(429) if "primary" in url else R(200, "from fallback")

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    llm.LLM._cooldown.clear()
    c = llm.LLM()
    assert c.chat("hi") == "from fallback"
    assert c.chat("hi again") == "from fallback"
    assert sum("primary" in h for h in hits) == 2                  # primary rested after rate limit
    llm.LLM._cooldown.clear()


def test_answers_cached_and_editable():
    c = client()
    register(c, "ans@x.com")
    c.post("/api/me/cv", files={"file": ("cv.txt", CV.encode(), "text/plain")})
    tok = c.post("/api/me/ext-token").json()["token"]
    H = {"X-Ext-Token": tok}
    c.put("/api/me/answers", json={"notice period": {"question": "Notice period?", "answer": "1 month"}})
    r = client().post("/api/ext/answer", headers=H, json={"question": "Notice period *"}).json()
    assert r == {"answer": "1 month", "cached": True}


def test_cv_check_and_gaps_and_hidden_skills():
    c = client()
    uid = register(c, "gaps@x.com")
    c.post("/api/me/cv", files={"file": ("cv.txt", CV.encode(), "text/plain")})
    seed_jobs(uid, 8)
    ins = c.get("/api/me/insights").json()
    g = ins["gaps"]
    assert g["jobs_analyzed"] == 8 and g["enough_data"]
    gap_names = [x["skill"] for x in g["gaps"]]
    assert "kubernetes" in gap_names and "terraform" in gap_names and "navis n4" not in gap_names
    assert any(x["skill"] == "navis n4" for x in g["strengths"])
    cv = ins["cv"]
    assert 0 <= cv["score"] <= 100 and {c_["id"] for c_ in cv["checks"]} >= {"contact", "numbers", "keywords", "dates"}
    kw_before = [x for x in cv["checks"] if x["id"] == "keywords"][0]
    assert "kubernetes" in kw_before["tip"]
    # "I have this" -> becomes a strength, rescoring is free, CV check reminds to add it to the CV file
    r = c.post("/api/me/skills", json={"skill": "K8s", "action": "have"}).json()
    assert r["rescored"] == 8
    g2 = c.get("/api/me/insights").json()
    assert "kubernetes" not in [x["skill"] for x in g2["gaps"]["gaps"]]
    hidden = [x for x in g2["cv"]["checks"] if x["id"] == "hidden"][0]
    assert "kubernetes" in hidden["tip"]
    # "Not yet" -> learning plan with resources
    c.post("/api/me/skills", json={"skill": "terraform", "action": "learning"})
    plan = c.get("/api/me/insights").json()["gaps"]["learning_plan"]
    assert plan[0]["skill"] == "terraform" and plan[0]["resources"][0]["url"].startswith("https://")
    # confirmed skills survive a new CV upload
    c.post("/api/me/cv", files={"file": ("cv.txt", CV.encode(), "text/plain")})
    assert "kubernetes" in c.get("/api/me/profile").json()["skills"]


def test_cv_check_rules_on_weak_cv():
    weak = "John\nResponsible for servers.\nWorked on network.\nHelped with support tickets for users.\nDate of birth: 1990"
    r = cv_check({}, weak, "cv.txt", None)
    ids = {c["id"]: c for c in r["checks"]}
    assert r["score"] < 50 and r["grade"] in ("Weak", "Needs work")
    assert not ids["contact"]["ok"] and not ids["verbs"]["ok"] and ids["personal"]["tip"]
    assert r["notes"]                                                # .txt warning
