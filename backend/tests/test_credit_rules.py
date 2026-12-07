"""The three credit rules: (1) unknown results and duplicates are free, (2) subscription
credits roll over while the plan is active and last 90 days after a cancellation,
(3) pack credits never expire."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.database as database
from app.models import CreditLedger, CreditWallet
from app.services.validator import ValidationResult
from tests.test_credits import _register, app  # noqa: F401  (shared test database setup)

STARTER = 25_000
PACK = 1_500


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def admin(client: TestClient) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/login", json={"email": "admin@example.com", "password": "Admin@12345"}
    )
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _me(client: TestClient, headers: dict[str, str]) -> dict:
    return client.get("/api/v1/credits/me", headers=headers).json()


def _uid(client: TestClient, headers: dict[str, str]) -> int:
    return client.get("/api/v1/auth/me", headers=headers).json()["id"]


def _assign(client, admin, uid, plan_id, grant=True):
    res = client.post(
        "/api/v1/admin/credits/assign-plan",
        headers=admin,
        json={"user_id": uid, "plan_id": plan_id, "grant_credits": grant},
    )
    assert res.status_code == 200, res.text
    return res.json()


def _pack(client, admin, uid):
    res = client.post(
        "/api/v1/admin/credits/grant-pack",
        headers=admin,
        json={"user_id": uid, "pack_id": f"topup_{PACK}"},
    )
    assert res.status_code == 200, res.text


def _wallet(uid: int) -> CreditWallet:
    db = database.SessionLocal()
    try:
        return db.get(CreditWallet, uid)
    finally:
        db.close()


def _update_wallet(uid: int, **values) -> None:
    db = database.SessionLocal()
    wallet = db.get(CreditWallet, uid)
    for key, value in values.items():
        setattr(wallet, key, value)
    db.commit()
    db.close()


def _unknown_result(email: str) -> ValidationResult:
    return ValidationResult(
        email=email,
        normalized_email=email,
        status="unknown",
        score=40,
        risk="unknown",
        checks={
            "syntax": {"status": "pass", "reason": None},
            "domain": {"status": "pass", "reason": None},
            "mx": {"status": "pass", "hosts": [], "reason": None},
            "disposable": {"value": False},
            "role_based": {"value": False},
            "smtp": {"status": "unknown", "reason": "mocked"},
            "catch_all": {"value": None, "reason": None},
        },
        score_reasons=["mocked unknown"],
        verified_at=datetime.now(timezone.utc),
        syntax_valid=True,
        domain_valid=True,
        mx_valid=True,
        disposable=False,
        role_based=False,
        smtp_status="unknown",
        catch_all=None,
        reason="mocked",
    )


# --- Rule 1: unknown results and duplicates are free -----------------------------


def test_batch_charges_unique_emails_only(client: TestClient):
    headers = _register(client, "rules-dupes@example.com")
    start = _me(client, headers)["balance"]
    res = client.post(
        "/api/v1/verify/batch",
        headers=headers,
        json={"emails": ["not-an-email", "NOT-AN-EMAIL", "not-an-email", "also bad"]},
    )
    assert res.status_code == 200, res.text
    assert res.json()["total"] == 2
    assert _me(client, headers)["balance"] == start - 2


def test_bulk_file_charges_unique_emails_only(client: TestClient):
    headers = _register(client, "rules-bulkdupes@example.com")
    start = _me(client, headers)["balance"]
    rows = "email\nbad-one\nBAD-ONE\nbad-two\nbad-one\n"
    res = client.post(
        "/api/v1/bulk",
        headers=headers,
        files={"file": ("dupes.csv", rows.encode(), "text/csv")},
    )
    assert res.status_code == 200, res.text
    assert res.json()["duplicates_removed"] == 2
    ledger = client.get("/api/v1/credits/ledger", headers=headers).json()["items"]
    charge = next(r for r in ledger if r["service_key"] == "bulk")
    assert charge["delta"] == -2


def test_unknown_refund_returns_subscription_credits(
    client: TestClient, admin, monkeypatch: pytest.MonkeyPatch
):
    headers = _register(client, "rules-unknown@example.com")
    start = _me(client, headers)["balance"]
    uid = _uid(client, headers)
    _assign(client, admin, uid, "starter")
    monkeypatch.setattr("app.api.verify.validate_email_address", _unknown_result)

    res = client.post("/api/v1/verify", headers=headers, json={"email": "maybe@example.com"})
    assert res.json()["status"] == "unknown"
    me = _me(client, headers)
    assert me["balance"] == start + STARTER  # charged, then refunded in full
    assert me["plan_credits"] == STARTER  # and back in the subscription part


# --- Rule 2: subscription credits roll over; 90 days after cancellation ---------


def test_subscription_credits_are_spent_first_and_roll_over(client: TestClient, admin):
    headers = _register(client, "rules-rollover@example.com")
    start = _me(client, headers)["balance"]
    uid = _uid(client, headers)
    _pack(client, admin, uid)
    _assign(client, admin, uid, "starter")
    me = _me(client, headers)
    assert (me["balance"], me["plan_credits"]) == (start + PACK + STARTER, STARTER)

    client.post("/api/v1/verify", headers=headers, json={"email": "bad"})
    me = _me(client, headers)
    assert (me["balance"], me["plan_credits"]) == (start + PACK + STARTER - 1, STARTER - 1)

    # Next month: unused credits stay and the new allotment is added on top
    db = database.SessionLocal()
    from app.models import User

    db.get(User, uid).plan_period_start = datetime.now(timezone.utc) - timedelta(days=31)
    db.commit()
    db.close()
    me = _me(client, headers)
    assert me["balance"] == start + PACK + 2 * STARTER - 1
    assert me["plan_credits"] == 2 * STARTER - 1
    assert me["plan_credits_expire_at"] is None


def test_cancelled_plan_keeps_credits_for_90_days_then_expires_them(client: TestClient, admin):
    headers = _register(client, "rules-cancel@example.com")
    start = _me(client, headers)["balance"]
    uid = _uid(client, headers)
    _pack(client, admin, uid)
    _assign(client, admin, uid, "starter")
    client.post("/api/v1/verify", headers=headers, json={"email": "bad"})  # spends 1 plan credit

    # Cancel: move to Free
    _assign(client, admin, uid, "free", grant=False)
    me = _me(client, headers)
    expires = datetime.fromisoformat(me["plan_credits_expire_at"].replace("Z", "+00:00"))
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    days = (expires - datetime.now(timezone.utc)).total_seconds() / 86400
    assert 89.9 < days <= 90
    # Still usable during the 90 days
    assert me["balance"] == start + PACK + STARTER - 1
    assert client.post("/api/v1/verify", headers=headers, json={"email": "bad"}).status_code == 200

    # Day 91: only the unused subscription credits go; pack (and welcome) credits stay
    _update_wallet(uid, plan_expires_at=datetime.now(timezone.utc) - timedelta(seconds=1))
    me = _me(client, headers)
    assert me["balance"] == start + PACK
    assert me["plan_credits"] == 0
    assert me["plan_credits_expire_at"] is None

    db = database.SessionLocal()
    expiry = [r for r in db.query(CreditLedger).filter(CreditLedger.user_id == uid) if r.service_key == "plan_expiry"]
    db.close()
    assert len(expiry) == 1 and expiry[0].delta == -(STARTER - 2)
    assert "90 days after the plan was cancelled" in expiry[0].reason

    # Only once
    assert _me(client, headers)["balance"] == start + PACK


def test_resubscribing_within_90_days_keeps_credits(client: TestClient, admin):
    headers = _register(client, "rules-resub@example.com")
    start = _me(client, headers)["balance"]
    uid = _uid(client, headers)
    _assign(client, admin, uid, "starter")
    _assign(client, admin, uid, "free", grant=False)
    assert _me(client, headers)["plan_credits_expire_at"] is not None

    _assign(client, admin, uid, "growth")
    me = _me(client, headers)
    assert me["plan_credits_expire_at"] is None
    assert me["plan_credits"] == STARTER + 150_000
    assert _wallet(uid).plan_expires_at is None


def test_changing_between_paid_plans_is_not_a_cancellation(client: TestClient, admin):
    headers = _register(client, "rules-switch@example.com")
    start = _me(client, headers)["balance"]
    uid = _uid(client, headers)
    _assign(client, admin, uid, "growth")
    _assign(client, admin, uid, "starter")
    me = _me(client, headers)
    assert me["plan_credits_expire_at"] is None
    assert me["plan_credits"] == 150_000 + STARTER


# --- Rule 3: pack credits never expire ---------------------------------------------


def test_pack_credits_never_expire(client: TestClient, admin):
    headers = _register(client, "rules-pack@example.com")
    start = _me(client, headers)["balance"]
    uid = _uid(client, headers)
    _pack(client, admin, uid)
    assert _me(client, headers)["plan_credits"] == 0
    # Even an expiry date in the past removes nothing when there are no subscription credits
    _update_wallet(uid, plan_expires_at=datetime.now(timezone.utc) - timedelta(days=1))
    assert _me(client, headers)["balance"] == start + PACK


def test_refund_of_pack_spending_does_not_become_subscription_credits(
    client: TestClient, admin, monkeypatch: pytest.MonkeyPatch
):
    headers = _register(client, "rules-packrefund@example.com")
    start = _me(client, headers)["balance"]
    uid = _uid(client, headers)
    _pack(client, admin, uid)
    monkeypatch.setattr("app.api.verify.validate_email_address", _unknown_result)
    client.post("/api/v1/verify", headers=headers, json={"email": "maybe@example.com"})
    me = _me(client, headers)
    assert (me["balance"], me["plan_credits"]) == (start + PACK, 0)
