"""Billing providers. Paddle (merchant of record) is implemented; the Provider interface lets you add
Paymob or another gateway later without touching the rest of the app.

Paddle setup (sandbox first):
  1. Paddle dashboard → Catalog: create a product "ApplyOver Pro" with prices (monthly, 3-month pass).
     Add country price overrides (e.g. lower for Egypt) on each price.
  2. Developer tools → Authentication: a client-side token (PADDLE_CLIENT_TOKEN) and an API key (PADDLE_API_KEY).
  3. Developer tools → Notifications: destination https://<your-domain>/api/billing/webhook/paddle with events
     subscription.* and transaction.completed → copy the secret key (PADDLE_WEBHOOK_SECRET).
  4. Paste the price IDs (pri_...) into config.yaml → billing.prices.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import time

import httpx

from . import db
from .settings import env, load_config

log = logging.getLogger("billing")


class Provider:
    name = "base"

    def client_config(self, user: dict) -> dict: ...
    def verify(self, raw: bytes, headers: dict) -> bool: ...
    def handle(self, event: dict) -> dict: ...
    def portal_url(self, user: dict) -> str | None: ...


def price_map() -> dict:
    return load_config()["billing"].get("prices") or {}


class Paddle(Provider):
    name = "paddle"

    @property
    def sandbox(self) -> bool:
        return env("PADDLE_ENV", "sandbox") != "live"

    @property
    def api_base(self) -> str:
        return "https://sandbox-api.paddle.com" if self.sandbox else "https://api.paddle.com"

    @property
    def configured(self) -> bool:
        return bool(env("PADDLE_CLIENT_TOKEN") and any(p.get("paddle_price_id") for p in price_map().values()))

    def client_config(self, user: dict) -> dict:
        prices = [{"key": k, "price_id": v.get("paddle_price_id"), "plan": v.get("plan"), "label": v.get("label", k),
                   "note": v.get("note", "")} for k, v in price_map().items() if v.get("paddle_price_id")]
        return {"provider": "paddle", "enabled": self.configured, "environment": "sandbox" if self.sandbox else "production",
                "token": env("PADDLE_CLIENT_TOKEN"), "prices": prices, "email": user["email"],
                "custom_data": {"user_id": str(user["id"])}}

    # ---- webhooks
    def verify(self, raw: bytes, headers: dict) -> bool:
        secret = env("PADDLE_WEBHOOK_SECRET")
        sig = headers.get("paddle-signature", "")
        if not secret or not sig:
            return False
        parts = {}
        for item in sig.split(";"):
            if "=" in item:
                k, v = item.split("=", 1)
                parts.setdefault(k.strip(), []).append(v.strip())
        ts = (parts.get("ts") or [""])[0]
        if not ts.isdigit():
            return False
        tolerance = int(env("PADDLE_WEBHOOK_TOLERANCE", "5"))
        if tolerance and abs(time.time() - int(ts)) > tolerance:
            return False
        expected = hmac.new(secret.encode(), f"{ts}:".encode() + raw, hashlib.sha256).hexdigest()
        return any(hmac.compare_digest(expected, h1) for h1 in parts.get("h1", []))  # several h1 during secret rotation

    def _user_id(self, data: dict) -> int | None:
        cd = data.get("custom_data") or {}
        try:
            uid = int(cd.get("user_id"))
            if db.get_user(uid):
                return uid
        except (TypeError, ValueError):
            pass
        return db.user_by_provider_ids(data.get("subscription_id") or (data.get("id") if str(data.get("id", "")).startswith("sub_") else None),
                                       data.get("customer_id"))

    def handle(self, event: dict) -> dict:
        etype, data = event.get("event_type", ""), event.get("data") or {}
        uid = self._user_id(data)
        if etype.startswith("subscription."):
            if not uid:
                log.warning("subscription event %s without a known user", data.get("id"))
                return {"user_id": None, "ignored": "unknown user"}
            price_id = ((data.get("items") or [{}])[0].get("price") or {}).get("id")
            key, plan = next(((k, v.get("plan")) for k, v in price_map().items() if v.get("paddle_price_id") == price_id),
                             (None, "pro"))
            period = data.get("current_billing_period") or {}
            sched = data.get("scheduled_change") or {}
            db.save_subscription(uid, provider="paddle", plan=plan, status=data.get("status"), price_key=key,
                                 provider_customer_id=data.get("customer_id"), provider_subscription_id=data.get("id"),
                                 current_period_end=period.get("ends_at") or data.get("canceled_at"),
                                 cancel_at_period_end=1 if sched.get("action") == "cancel" else 0)
            return {"user_id": uid}
        if etype == "transaction.completed":
            totals = ((data.get("details") or {}).get("totals") or {})
            try:
                amount = int(totals.get("grand_total"))
            except (TypeError, ValueError):
                amount = None
            if uid and data.get("customer_id") and not (db.get_subscription(uid) or {}).get("provider_customer_id"):
                db.save_subscription(uid, provider="paddle", provider_customer_id=data.get("customer_id"),
                                     provider_subscription_id=data.get("subscription_id"))
            return {"user_id": uid, "amount_minor": amount, "currency": data.get("currency_code")}
        return {"user_id": uid, "ignored": etype}

    def portal_url(self, user: dict) -> str | None:
        s = db.get_subscription(user["id"]) or {}
        if s.get("provider") != "paddle" or not s.get("provider_customer_id") or not env("PADDLE_API_KEY"):
            return None
        body = {"subscription_ids": [s["provider_subscription_id"]]} if s.get("provider_subscription_id") else {}
        r = httpx.post(f"{self.api_base}/customers/{s['provider_customer_id']}/portal-sessions", json=body, timeout=20,
                       headers={"Authorization": f"Bearer {env('PADDLE_API_KEY')}"})
        r.raise_for_status()
        return ((r.json().get("data") or {}).get("urls") or {}).get("general", {}).get("overview")


PROVIDERS = {"paddle": Paddle}


def provider(name: str | None = None) -> Provider:
    return PROVIDERS[name or load_config()["billing"].get("provider", "paddle")]()
