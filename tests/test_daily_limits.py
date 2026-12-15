"""Daily limits for free users: AI actions/day, AI letters/day, AI scoring only for recently active users."""
from app import db, pipeline, plans
from app.settings import load_config


def _user(email, active_days_ago=0):
    uid = db.create_user(email, "x" * 20) if hasattr(db, "create_user") else None
    return uid


def test_free_limits_defaults():
    lim = load_config()["plans"]["free"]["limits"]
    assert lim["ai_calls_per_day"] == 8 and lim["ai_letters_per_day"] == 3 and lim["ai_active_days"] == 3


def test_letter_daily_cap(monkeypatch):
    u = {"id": 987654, "role": "user"}
    monkeypatch.setattr(plans, "plan_of", lambda user: "free")
    for k in (plans.day_key("letters_d", u["id"]), plans.month_key("letters", u["id"])):
        db.kv_set(k, "0")
    for _ in range(3):
        assert plans.letter_allowance(u)[0]
        plans.count_letter(u)
    ok, why = plans.letter_allowance(u)
    assert not ok and why == "day"
    assert int(db.kv_get(plans.month_key("letters", u["id"]), "0")) == 3


def test_active_within():
    now = db.now()
    assert db.active_within({"last_active": now}, 3)
    assert not db.active_within({"last_active": "2020-01-01T00:00:00"}, 3)
    assert db.active_within({"last_active": None, "last_login": now}, 3)


def test_inactive_user_gets_no_ai_scores(monkeypatch):
    calls = []
    user = {"id": 1, "role": "user", "last_active": "2020-01-01T00:00:00", "llm_key_enc": None}

    class FakeLLM:
        enabled = True

    monkeypatch.setattr(db, "get_user", lambda uid: user)
    monkeypatch.setattr(db, "get_profile", lambda uid: {"data": {"skills": ["python"]}})
    monkeypatch.setattr(db, "list_matches", lambda uid, status, limit: [{"id": 5, "job_id": 9, "keyword_score": 90, "score_reasons": []}])
    monkeypatch.setattr(db, "get_job", lambda jid: {"skills": "[]"})
    monkeypatch.setattr(db, "update_match", lambda *a, **k: None)
    monkeypatch.setattr(pipeline, "client_for", lambda u: FakeLLM())
    monkeypatch.setattr(pipeline, "llm_score", lambda *a, **k: calls.append(1) or {"score": 95})
    r = pipeline.score_user(1, 10, load_config())
    assert r["ai"] == 0 and r["scored"] == 1 and not calls
    user["last_active"] = db.now()
    r = pipeline.score_user(1, 10, load_config())
    assert r["ai"] == 1 and calls
