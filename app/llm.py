"""Free LLM access (OpenAI-compatible chat API).

* Shared service key: Gemini or Groq free tier, configured in .env, with a daily quota per user.
* Users can paste their OWN free Gemini/Groq key in Settings: stored encrypted, no quota.
If nothing is configured, every caller falls back to rule-based logic.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time

import httpx

from .settings import env, load_config

log = logging.getLogger("llm")

PROVIDERS = {
    # Model names change over time — override with LLM_USER_GEMINI_MODEL / LLM_USER_GROQ_MODEL in .env
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", env("LLM_USER_GEMINI_MODEL", "gemini-3.1-flash-lite")),
    "groq": ("https://api.groq.com/openai/v1", env("LLM_USER_GROQ_MODEL", "openai/gpt-oss-120b")),
}


GEMINI_API = "https://generativelanguage.googleapis.com/v1beta"


def is_gemini(base_url: str) -> bool:
    return "generativelanguage.googleapis.com" in (base_url or "")


def _model_path(model: str) -> str:
    return model if model.startswith("models/") else f"models/{model}"


def gemini_request(prompt: str, system: str, temperature: float, max_tokens: int, json_mode: bool = False) -> dict:
    cfg = {"temperature": temperature, "maxOutputTokens": max_tokens}
    if json_mode:
        cfg["responseMimeType"] = "application/json"
    return {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "systemInstruction": {"parts": [{"text": system}]}, "generationConfig": cfg}


def gemini_text(resp: dict) -> str:
    try:
        parts = resp["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError, TypeError):
        return ""
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))


class LLM:
    """One logical client over one or more OpenAI-compatible endpoints.
    The shared client tries the primary free provider, then the fallback (e.g. Gemini -> Groq)."""
    _shared_lock = threading.Lock()
    _shared_last = 0.0
    _cooldown: dict = {}  # endpoint -> unix time until which it is rate-limited

    def __init__(self, base_url: str = "", api_key: str = "", model: str = "", shared: bool = True) -> None:
        if base_url:
            self.endpoints = [(base_url.rstrip("/"), api_key, model)]
        else:
            self.endpoints = [(env("LLM_BASE_URL").rstrip("/"), env("LLM_API_KEY", "none"), env("LLM_MODEL"))]
            if env("LLM_FALLBACK_BASE_URL") and env("LLM_FALLBACK_MODEL") and env("LLM_FALLBACK_API_KEY"):
                self.endpoints.append((env("LLM_FALLBACK_BASE_URL").rstrip("/"), env("LLM_FALLBACK_API_KEY", "none"),
                                       env("LLM_FALLBACK_MODEL")))
        local = ("localhost", "127.0.0.1")
        # skip endpoints with no key (except a local Ollama) so we never waste time on calls that can't succeed
        self.endpoints = [e for e in self.endpoints if e[0] and e[2] and (e[1] not in ("", "none") or any(h in e[0] for h in local))]
        self.base_url = self.endpoints[0][0] if self.endpoints else ""
        self.model = self.endpoints[0][2] if self.endpoints else ""
        self.min_interval = float(env("LLM_MIN_INTERVAL_SECONDS", "2"))
        self.shared = shared
        self._last = 0.0

    @property
    def enabled(self) -> bool:
        return bool(self.endpoints)

    def _throttle(self) -> None:
        if self.shared:  # one service key for everyone: throttle globally
            with LLM._shared_lock:
                wait = self.min_interval - (time.time() - LLM._shared_last)
                if wait > 0:
                    time.sleep(wait)
                LLM._shared_last = time.time()
        else:
            wait = self.min_interval - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()

    def chat(self, prompt: str, system: str = "You are a precise career assistant.",
             temperature: float = 0.3, max_tokens: int = 1200) -> str | None:
        if not self.enabled:
            return None
        for base, key, model in self.endpoints:
            if LLM._cooldown.get(base, 0) > time.time():
                continue  # this provider is rate-limited right now: try the next one
            gemini = is_gemini(base)
            if gemini:
                # Google's own API with the x-goog-api-key header. New AI Studio keys ("AQ." auth keys)
                # are rejected when sent as "Authorization: Bearer" on the OpenAI-compatible path.
                url, headers = f"{GEMINI_API}/{_model_path(model)}:generateContent", {"x-goog-api-key": key}
                body = gemini_request(prompt, system, temperature, max_tokens)
            else:
                url, headers = f"{base}/chat/completions", {"Authorization": f"Bearer {key}"}
                body = {"model": model, "temperature": temperature, "max_tokens": max_tokens,
                        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
            for attempt in range(2):
                try:
                    self._throttle()
                    r = httpx.post(url, json=body, timeout=90, headers=headers)
                    if r.status_code == 429:
                        if attempt == 0:
                            time.sleep(5)
                            continue
                        LLM._cooldown[base] = time.time() + 300  # rest this provider for 5 minutes
                        log.warning("LLM %s rate-limited; switching provider", base)
                        break
                    r.raise_for_status()
                    return gemini_text(r.json()) if gemini else r.json()["choices"][0]["message"]["content"]
                except Exception as e:  # noqa: BLE001
                    log.warning("LLM call to %s failed: %s", base, e)
                    time.sleep(2)
        return None  # every provider failed -> callers fall back to rule-based logic

    def chat_json(self, prompt: str, **kw):
        return parse_json(self.chat(prompt + "\n\nReply with valid JSON only, no commentary.", **kw))


class QuotaLLM(LLM):
    """The shared key, metered per user per day."""

    def __init__(self, user_id: int, limit: int) -> None:
        super().__init__()
        self.user_id, self.limit = user_id, limit

    @property
    def remaining(self) -> int:
        from . import db
        return max(0, self.limit - db.ai_calls_today(self.user_id))

    @property
    def enabled(self) -> bool:
        if not super().enabled or self.remaining <= 0:
            return False
        from . import db  # global safety cap across all users
        return db.ai_calls_global_today() < load_config()["limits"]["ai_calls_global_per_day"]

    def chat(self, prompt: str, **kw) -> str | None:
        if not self.enabled:
            return None
        from . import db
        db.ai_incr(self.user_id)
        return super().chat(prompt, **kw)


def client_for(user: dict | None) -> LLM:
    """User's own key if they added one, otherwise the shared key with a daily quota."""
    from .security import decrypt_str
    if user and user.get("llm_key_enc") and user.get("llm_provider") in PROVIDERS:
        base, model = PROVIDERS[user["llm_provider"]]
        return LLM(base, decrypt_str(user["llm_key_enc"]), model, shared=False)
    if user:
        from .plans import limits_for
        return QuotaLLM(user["id"], limits_for(user).get("ai_calls_per_day", load_config()["limits"]["ai_calls_per_user_per_day"]))
    return LLM()


def parse_json(text: str | None):
    if not text:
        return None
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"(\{.*\}|\[.*\])", text, re.S)
        if m:
            try:
                return json.loads(m.group(1))
            except json.JSONDecodeError:
                return None
    return None


llm = LLM()
