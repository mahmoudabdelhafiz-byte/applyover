"""Plans, limits, Paddle webhooks (signed, idempotent), portal, Pro features, admin grants."""
import hashlib
import hmac
import json
import time
from datetime import datetime, timedelta, timezone

import tests.test_core as core  # noqa: F401
from app import db, plans
from app.sources.base import make_job
from tests.test_service import CV, client, make_admin, register

SECRET = "pdl_ntfset_test_secret"


def setup_paddle(monkeypatch):
    monkeypatch.setenv("PADDLE_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("PADDLE_CLIENT_TOKEN", "test_clienttoken")
    monkeypatch.setenv("PADDLE_API_KEY", "pdl_apikey")
    real = plans.load_config

    def cfg():
        c = real()
        c["billing"]["prices"] = {"pro_monthly": {"paddle_price_id": "pri_month", "plan": "pro", "label": "Pro monthly"},
                                  "pro_3months": {"paddle_price_id": "pri_3m", "plan": "pro", "label": "3 months"}}
        return c
    import app.billing as billing
    monkeypatch.setattr(billing, "load_config", cfg)


def signed(body: dict, ts=None, secret=SECRET):
    raw = json.dumps(body).encode()
    ts = str(int(ts or time.time()))
    h1 = hmac.new(secret.encode(), f"{ts}:".encode() + raw, hashlib.sha256).hexdigest()
    return raw, {"Paddle-Signature": f"ts={ts};h1={h1}", "Content-Type": "application/json"}


def sub_event(uid, status="active", ends_days=30, event_id=None, scheduled_cancel=False, price="pri_month"):
    end = (datetime.now(timezone.utc) + timedelta(days=ends_days)).isoformat()
    return {"event_id": event_id or f"evt_{time.time_ns()}", "event_type": "subscription.updated",
            "data": {"id": f"sub_{uid}", "status": status, "customer_id": f"ctm_{uid}", "custom_data": {"user_id": str(uid)},
                     "items": [{"price": {"id": price}}], "current_billing_period": {"ends_at": end},
                     "scheduled_change": {"action": "cancel"} if scheduled_cancel else None}}


def test_webhook_signature_and_subscription_lifecycle(monkeypatch):
    setup_paddle(monkeypatch)
    c = client()
    uid = register(c, "payer@x.com")
    w = client()
    assert c.get("/api/me").json()["plan"] == "free"
    # bad / missing / stale signatures are rejected
    raw, h = signed(sub_event(uid))
    assert w.post("/api/billing/webhook/paddle", content=raw, headers={**h, "Paddle-Signature": h["Paddle-Signature"][:-2] + "00"}).status_code == 401
    assert w.post("/api/billing/webhook/paddle", content=raw, headers={"Content-Type": "application/json"}).status_code == 401
    raw_old, h_old = signed(sub_event(uid), ts=time.time() - 600)
    assert w.post("/api/billing/webhook/paddle", content=raw_old, headers=h_old).status_code == 401
    assert w.post("/api/billing/webhook/unknown", content=raw, headers=h).status_code == 404
    # valid -> Pro
    assert w.post("/api/billing/webhook/paddle", content=raw, headers=h).json() == {"ok": True}
    assert c.get("/api/me").json()["plan"] == "pro"
    s = db.get_subscription(uid)
    assert s["provider_customer_id"] == f"ctm_{uid}" and s["price_key"] == "pro_monthly"
    # same event again is ignored
    assert w.post("/api/billing/webhook/paddle", content=raw, headers=h).json()["duplicate"] is True
    # scheduled cancel keeps Pro until period end; canceled with past end -> Free
    raw, h = signed(sub_event(uid, scheduled_cancel=True))
    w.post("/api/billing/webhook/paddle", content=raw, headers=h)
    assert db.get_subscription(uid)["cancel_at_period_end"] == 1 and c.get("/api/me").json()["plan"] == "pro"
    raw, h = signed(sub_event(uid, status="canceled", ends_days=5))
    w.post("/api/billing/webhook/paddle", content=raw, headers=h)
    assert c.get("/api/me").json()["plan"] == "pro"                      # paid period not over yet
    raw, h = signed(sub_event(uid, status="canceled", ends_days=-1))
    w.post("/api/billing/webhook/paddle", content=raw, headers=h)
    assert c.get("/api/me").json()["plan"] == "free"


def test_transaction_revenue_and_unknown_user(monkeypatch):
    setup_paddle(monkeypatch)
    c = client()
    uid = register(c, "revenue@x.com")
    w = client()
    tx = {"event_id": "evt_tx_1", "event_type": "transaction.completed",
          "data": {"id": "txn_1", "customer_id": "ctm_rev", "subscription_id": "sub_rev", "custom_data": {"user_id": str(uid)},
                   "currency_code": "SAR", "details": {"totals": {"grand_total": "3900"}}}}
    raw, h = signed(tx)
    assert w.post("/api/billing/webhook/paddle", content=raw, headers=h).status_code == 200
    admin, _ = make_admin("billing-admin@x.com")
    b = admin.get("/api/admin/billing").json()
    assert any(r["currency"] == "SAR" and r["amount_minor"] >= 3900 for r in b["revenue"]) and b["configured"]
    raw, h = signed({**sub_event(999999), "event_id": "evt_nobody"})
    assert w.post("/api/billing/webhook/paddle", content=raw, headers=h).status_code == 200
    assert db.get_subscription(999999) is None


def test_checkout_config_and_portal(monkeypatch):
    setup_paddle(monkeypatch)
    c = client()
    uid = register(c, "portal@x.com")
    info = c.get("/api/billing").json()
    co = info["checkout"]
    assert co["enabled"] and co["environment"] == "sandbox" and co["custom_data"] == {"user_id": str(uid)}
    assert [p["price_id"] for p in co["prices"]] == ["pri_month", "pri_3m"] and info["summary"]["plan"] == "free"
    assert c.post("/api/billing/portal").status_code == 400            # nothing to manage yet
    db.save_subscription(uid, provider="paddle", plan="pro", status="active", provider_customer_id="ctm_p",
                         provider_subscription_id="sub_p")
    import app.billing as billing
    calls = {}

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"data": {"urls": {"general": {"overview": "https://sandbox-customer-portal.paddle.com/x"}}}}

    def fake_post(url, **kw):
        calls.update(url=url, auth=kw["headers"]["Authorization"], json=kw["json"])
        return R()
    monkeypatch.setattr(billing.httpx, "post", fake_post)
    assert c.post("/api/billing/portal").json()["url"].startswith("https://sandbox-customer-portal")
    assert calls["url"] == "https://sandbox-api.paddle.com/customers/ctm_p/portal-sessions"
    assert calls["auth"] == "Bearer pdl_apikey" and calls["json"] == {"subscription_ids": ["sub_p"]}


def test_free_limits_letters_applications_and_pro_features():
    c = client()
    uid = register(c, "limits@x.com")
    c.post("/api/me/cv", files={"file": ("cv.txt", CV.encode(), "text/plain")})
    tok = c.post("/api/me/ext-token").json()["token"]
    H = {"X-Ext-Token": tok}
    free = plans.plans()["free"]["limits"]
    # letters: allowance counted, then template letters; "Rewrite" refused with 402
    ids = []
    for i in range(free["ai_letters_per_month"] + 2):
        jid, _ = db.upsert_job(make_job("remotive", f"lim{uid}-{i}", f"IT Manager {i}", f"Co {i}", f"https://e.com/l{uid}{i}",
                                        "Navis N4, SQL Server, EDI", "Jeddah"))
        db.add_match(uid, jid, 70, [])
    for m in db.list_matches(uid, limit=100):
        db.update_match(m["id"], status="ready")
        ids.append(m["id"])
    for mid in ids:
        assert c.get(f"/api/matches/{mid}").json()["cover_letter"]
    # the daily cap is reached first (3 a day), the rest get template letters
    assert int(db.kv_get(plans.month_key("letters", uid))) == min(free["ai_letters_per_day"], free["ai_letters_per_month"])
    assert c.post(f"/api/matches/{ids[0]}/letter").status_code == 402
    # applications per day
    c.post("/api/matches/approve", json={"ids": ids})
    claimed = 0
    while True:
        m = client().post("/api/ext/claim", headers=H).json()
        if not m["match"]:
            assert "plan" in m["reason"]
            break
        client().post("/api/ext/result", headers=H, json={"match_id": m["match"]["id"], "status": "applied"})
        claimed += 1
    assert claimed == free["applications_per_day"]
    # Pro features are gated
    assert c.post(f"/api/matches/{ids[0]}/interview").status_code == 402
    sal = c.get("/api/me/salary-insights").json()
    assert sal.get("needs_preferences")
    # admin grants Pro -> limits rise, interview prep works (template without AI), revocable
    admin, _ = make_admin("granter@x.com")
    assert admin.post(f"/api/admin/users/{uid}/plan", json={"plan": "pro", "days": 30, "note": "tester"}).status_code == 200
    assert c.get("/api/me").json()["plan"] == "pro"
    assert c.get("/api/me/stats").json()["daily_limit"] == plans.plans()["pro"]["limits"]["applications_per_day"]
    q = c.post(f"/api/matches/{ids[0]}/interview").json()
    assert len(q["questions"]) == 8 and q["template"] is True
    assert c.post(f"/api/matches/{ids[0]}/letter").status_code == 200     # Pro allowance is larger
    assert admin.delete(f"/api/admin/users/{uid}/plan").status_code == 200
    assert c.get("/api/me").json()["plan"] == "free"
    assert any(a["action"] == "grant_plan" for a in db.list_audit())


def test_admin_cannot_override_paid_and_pricing_page():
    c = client()
    uid = register(c, "paidalready@x.com")
    db.save_subscription(uid, provider="paddle", plan="pro", status="active")
    admin, _ = make_admin("noover@x.com")
    assert admin.post(f"/api/admin/users/{uid}/plan", json={"plan": "pro", "days": 5}).status_code == 400
    assert admin.delete(f"/api/admin/users/{uid}/plan").status_code == 400
    assert client().get("/pricing").status_code == 200
    p = client().get("/api/plans").json()
    assert set(p["plans"]) == {"free", "pro"}


def test_salary_insights_free_vs_pro():
    base = {"desired_titles": ["Data Engineer"], "level": "senior", "work_modes": ["remote"], "employment_types": ["full-time"],
            "target_countries": ["Qatar"], "current_country": "Egypt", "salary_currency": "USD", "salary_period": "monthly"}
    for i in range(6):
        u = client()
        register(u, f"sal{i}@x.com")
        u.put("/api/me/preferences", json={**base, "salary_amount": 4000 + 500 * i})
    me = client()
    uid = register(me, "salme@x.com")
    me.put("/api/me/preferences", json={**base, "salary_amount": 5000})
    d = me.get("/api/me/salary-insights").json()
    assert d["full"] is False and d["family"]["median"] and "p25" not in d["family"] and d["by_country"] == []
    db.save_subscription(uid, provider="manual", plan="pro", status="granted",
                         current_period_end=(datetime.now(timezone.utc) + timedelta(days=3)).isoformat())
    d = me.get("/api/me/salary-insights").json()
    assert d["full"] and d["family"]["p25"] and d["by_country"][0]["country"] == "Qatar" and d["by_level"]
