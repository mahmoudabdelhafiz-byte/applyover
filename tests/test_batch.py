"""Nightly scoring through the Gemini Batch API: submit, collect, fallback, expiry."""
import json

import tests.test_core as core  # noqa: F401
from app import batch, db
from app.sources.base import make_job
from tests.test_service import CV, client, register


class Resp:
    def __init__(self, data, code=200):
        self._d, self.status_code = data, code

    def json(self):
        return self._d

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def gemini_env(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_MODEL", "gemini-3.1-flash-lite")


def new_match(email, tag):
    c = client()
    uid = register(c, email)
    c.post("/api/me/cv", files={"file": ("cv.txt", CV.encode(), "text/plain")})
    jid, _ = db.upsert_job(make_job("remotive", f"b-{tag}", "IT Operations Manager", f"Batch Co {tag}", f"https://e.com/{tag}",
                                    "Navis N4, SQL Server, EDI, Oracle, team leadership", "Jeddah"))
    db.add_match(uid, jid, 90, ["keyword"])
    m = [x for x in db.list_matches(uid) if x["job_id"] == jid][0]
    db.update_match(m["id"], keyword_score=90)
    return uid, m["id"]


def test_submit_then_collect(monkeypatch):
    gemini_env(monkeypatch)
    uid, mid = new_match("batch1@x.com", "one")
    sent = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        assert url.endswith("models/gemini-3.1-flash-lite:batchGenerateContent")
        assert headers["x-goog-api-key"] == "test-key"
        reqs = json["batch"]["input_config"]["requests"]["requests"]
        sent["keys"] = [r["metadata"]["key"] for r in reqs]
        assert reqs[0]["request"]["generationConfig"]["responseMimeType"] == "application/json"
        return Resp({"name": "batches/abc123"})

    monkeypatch.setattr(batch.httpx, "post", fake_post)
    before = db.ai_calls_today(uid)
    out = batch.submit_scoring()
    assert out["mode"] == "batch" and "batches/abc123" in out["batches"]
    assert f"m{mid}" in sent["keys"]
    m = db.get_match(uid, mid)
    assert m["ai_pending"] == 1 and m["status"] == "ready" and m["score"] == 90  # keyword score shown meanwhile
    assert db.ai_calls_today(uid) == before + 1  # still counts toward the daily caps

    # still running: nothing changes
    monkeypatch.setattr(batch.httpx, "get", lambda *a, **k: Resp({"name": "batches/abc123", "metadata": {"state": "JOB_STATE_RUNNING"}}))
    assert batch.collect()["finished"] == 0
    assert db.get_match(uid, mid)["ai_pending"] == 1

    # done: the AI score replaces the keyword score
    text = json.dumps({"score": 41, "reasons": ["Some overlap"], "missing": ["Kubernetes"]})
    done = {"name": "batches/abc123", "metadata": {"state": "JOB_STATE_SUCCEEDED"},
            "response": {"inlinedResponses": {"inlinedResponses": [
                {"metadata": {"key": f"m{mid}"}, "response": {"candidates": [{"content": {"parts": [{"text": text}]}}]}}]}}}
    monkeypatch.setattr(batch.httpx, "get", lambda *a, **k: Resp(done))
    out = batch.collect()
    assert out["updated"] >= 1
    m = db.get_match(uid, mid)
    assert m["score"] == 41 and m["status"] == "low_match" and m["ai_pending"] == 0
    assert m["missing_skills"] == ["Kubernetes"]
    assert not any(b["name"] == "batches/abc123" for b in db.open_batches())


def test_submit_failure_falls_back_to_instant(monkeypatch):
    gemini_env(monkeypatch)
    uid, mid = new_match("batch2@x.com", "two")
    monkeypatch.setattr(batch.httpx, "post", lambda *a, **k: Resp({}, 500))
    import app.matcher as matcher
    monkeypatch.setattr(matcher, "llm_score", lambda *a, **k: {"score": 88, "reasons": ["Strong fit"], "missing": []})
    out = batch.submit_scoring()
    assert out["instant_fallback"] >= 1
    m = db.get_match(uid, mid)
    assert m["score"] == 88 and m["status"] == "ready" and not m["ai_pending"]


def test_expired_batch_keeps_keyword_scores(monkeypatch):
    gemini_env(monkeypatch)
    uid, mid = new_match("batch3@x.com", "three")
    monkeypatch.setattr(batch.httpx, "post", lambda *a, **k: Resp({"name": "batches/exp1"}))
    batch.submit_scoring()
    monkeypatch.setattr(batch.httpx, "get", lambda *a, **k: Resp({"metadata": {"state": "JOB_STATE_EXPIRED"}}))
    batch.collect()
    m = db.get_match(uid, mid)
    assert m["score"] == 90 and m["ai_pending"] == 0 and m["status"] == "ready"


def test_not_gemini_means_instant(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-oss-120b")
    assert not batch.available()
    import app.pipeline as pipeline
    monkeypatch.setattr(pipeline, "score_all", lambda: {"users": 0, "scored": 0, "ready": 0})
    assert batch.submit_scoring()["mode"] == "instant"


def test_result_helpers():
    assert batch.state_of({"state": "JOB_STATE_SUCCEEDED"}) == "JOB_STATE_SUCCEEDED"
    assert batch.results_of({"dest": {"inlinedResponses": [{"a": 1}]}}) == [{"a": 1}]
    assert batch.text_of({"candidates": [{"content": {"parts": [{"text": "x", "thought": True}, {"text": "{}"}]}}]}) == "{}"
