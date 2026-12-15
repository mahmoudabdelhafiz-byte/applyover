"""Gemini keys (incl. new 'AQ.' auth keys) go to the native API with x-goog-api-key, never as Bearer."""
from app import llm


class R:
    status_code = 200

    def __init__(self, d):
        self.d = d

    def json(self):
        return self.d

    def raise_for_status(self):
        pass


def test_gemini_uses_native_api(monkeypatch):
    seen = {}

    def fake_post(url, json=None, timeout=None, headers=None):
        seen.update(url=url, headers=headers, body=json)
        return R({"candidates": [{"content": {"parts": [{"text": "thinking", "thought": True}, {"text": "Hello"}]}}]})

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    c = llm.LLM("https://generativelanguage.googleapis.com/v1beta/openai", "AQ.test", "gemini-3.1-flash-lite", shared=False)
    assert c.chat("hi", system="sys", max_tokens=50) == "Hello"
    assert seen["url"] == "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent"
    assert seen["headers"] == {"x-goog-api-key": "AQ.test"}
    assert seen["body"]["systemInstruction"]["parts"][0]["text"] == "sys"
    assert seen["body"]["generationConfig"]["maxOutputTokens"] == 50


def test_other_providers_keep_openai_format(monkeypatch):
    seen = {}

    def fake_post(url, json=None, timeout=None, headers=None):
        seen.update(url=url, headers=headers)
        return R({"choices": [{"message": {"content": "Hi"}}]})

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    c = llm.LLM("https://api.groq.com/openai/v1", "gsk_x", "openai/gpt-oss-120b", shared=False)
    assert c.chat("hi") == "Hi"
    assert seen["url"].endswith("/chat/completions") and seen["headers"]["Authorization"] == "Bearer gsk_x"
