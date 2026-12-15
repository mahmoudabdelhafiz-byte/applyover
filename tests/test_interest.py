"""'Would you use CV Review?' question: per-user answer, counts for admins only, deleted with the account."""
import tests.test_core as core  # noqa: F401
from app import db
from tests.test_service import client, make_admin, register


def test_interest_flow():
    c = client()
    uid = register(c, "interest1@x.com", talent=True)
    assert c.get("/api/me/interest").json() == {}
    assert c.post("/api/me/interest", json={"feature": "nope", "answer": True}).status_code == 400
    assert c.post("/api/me/interest", json={"feature": "cv_review", "answer": True}).status_code == 200
    assert c.get("/api/me/interest").json() == {"cv_review": True}
    assert c.get("/api/me/export").json()["feature_interest"] == {"cv_review": True}
    s = db.interest_summary("cv_review")
    assert s["yes"] >= 1 and s["yes_in_talent_pool"] >= 1
    c.post("/api/me/interest", json={"feature": "cv_review", "answer": False})  # change of mind replaces the answer
    assert db.get_interest(uid) == {"cv_review": False}
    db.delete_user(uid)
    assert db.get_interest(uid) == {}


def test_admin_sees_counts_not_people():
    a, _ = make_admin("interest-admin@x.com")
    i = a.get("/api/admin/overview").json()["interest"]
    assert {"yes", "no", "yes_target", "active_target", "active_users_30_days"} <= set(i)
    assert i["yes_target"] == 150 and i["active_target"] == 500
    assert client().get("/api/admin/overview").status_code in (401, 403)
