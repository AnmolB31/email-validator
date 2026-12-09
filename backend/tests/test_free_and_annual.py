"""Free plan monthly reset, Free bulk row limit, and annual billing on plan assign."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import app.database as database
from app.models import CreditLedger, User
from app.services.bulk_input import parse_email_list
from tests.test_credits import _register, app  # noqa: F401  (shared test database setup)


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _admin(client: TestClient) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/login", json={"email": "admin@example.com", "password": "Admin@12345"}
    )
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _user_id(client: TestClient, headers: dict[str, str]) -> int:
    return client.get("/api/v1/auth/me", headers=headers).json()["id"]


def _set_period_start(user_id: int, when: datetime) -> None:
    db = database.SessionLocal()
    user = db.get(User, user_id)
    user.plan_period_start = when
    db.commit()
    db.close()


def _last_month() -> datetime:
    first = datetime.now(timezone.utc).replace(day=1)
    return first - timedelta(days=1)


def _balance(client: TestClient, headers: dict[str, str]) -> int:
    return client.get("/api/v1/credits/me", headers=headers).json()["balance"]


def test_free_credits_reset_to_250_on_the_first(client: TestClient):
    headers = _register(client, "freereset@example.com")
    uid = _user_id(client, headers)
    assert _balance(client, headers) == 5  # signup grant (WELCOME_CREDITS=5 in tests)

    # Same month: nothing happens
    assert _balance(client, headers) == 5

    # New month: topped back up to 250 — not 5 + 250, unused credits do not roll over
    _set_period_start(uid, _last_month())
    assert _balance(client, headers) == 250
    # Only once per month
    assert _balance(client, headers) == 250

    db = database.SessionLocal()
    reasons = [r.reason for r in db.query(CreditLedger).filter(CreditLedger.user_id == uid)]
    db.close()
    assert reasons.count("Monthly free credits") == 1


def test_free_reset_keeps_pack_credits(client: TestClient):
    headers = _register(client, "freepack@example.com")
    uid = _user_id(client, headers)
    res = client.post(
        "/api/v1/admin/credits/grant-pack",
        headers=_admin(client),
        json={"user_id": uid, "pack_id": "topup_1500"},
    )
    assert res.status_code == 200, res.text
    _set_period_start(uid, _last_month())
    assert _balance(client, headers) == 1_505  # above 250: nothing added, nothing taken


def test_free_bulk_file_limited_to_1000_rows(client: TestClient):
    headers = _register(client, "freebulk@example.com")
    rows = "email\n" + "".join(f"u{i}@example.com\n" for i in range(1_001))
    res = client.post(
        "/api/v1/bulk",
        headers=headers,
        files={"file": ("list.csv", rows.encode(), "text/csv")},
    )
    assert res.status_code == 400
    assert "maximum of 1000 rows on the Free plan" in res.json()["detail"]
    assert _balance(client, headers) == 5  # nothing charged


def test_granted_credits_unlock_large_free_files(client: TestClient):
    # Admin-granted credits above the 250 free ones may be spent on big files on the Free plan
    headers = _register(client, "freegrant@example.com")
    uid = _user_id(client, headers)
    assert client.get("/api/v1/credits/me", headers=headers).json()["bulk_max_rows"] == 1_000
    res = client.post(
        "/api/v1/admin/credits/grant-pack",
        headers=_admin(client),
        json={"user_id": uid, "pack_id": "topup_1500"},
    )
    assert res.status_code == 200, res.text
    assert client.get("/api/v1/credits/me", headers=headers).json()["bulk_max_rows"] == 50_000

    rows = "email\n" + "".join(f"g{i}@example.com\n" for i in range(1_200))
    res = client.post(
        "/api/v1/bulk",
        headers=headers,
        files={"file": ("list.csv", rows.encode(), "text/csv")},
    )
    assert res.status_code in (200, 201, 202), res.text
    assert _balance(client, headers) == 1_505 - 1_200  # paid from the granted credits


def test_row_limit_only_applies_when_given():
    rows = ("email\n" + "".join(f"u{i}@example.com\n" for i in range(1_001))).encode()
    assert len(parse_email_list(rows)) == 1_001
    with pytest.raises(HTTPException):
        parse_email_list(rows, max_rows=1_000)


def test_assign_annual_plan(client: TestClient):
    headers = _register(client, "annual@example.com")
    uid = _user_id(client, headers)
    res = client.post(
        "/api/v1/admin/credits/assign-plan",
        headers=_admin(client),
        json={"user_id": uid, "plan_id": "starter", "billing": "annual"},
    )
    assert res.status_code == 200, res.text
    assert "annual, $239.90 billed upfront" in res.json()["message"]
    # Credits month by month: one month now, not twelve
    assert res.json()["balance"] == 5 + 25_000

    db = database.SessionLocal()
    last = (
        db.query(CreditLedger)
        .filter(CreditLedger.user_id == uid)
        .order_by(CreditLedger.id.desc())
        .first()
    )
    db.close()
    assert last.reason.startswith("Plan assign: Starter (annual, $239.90 billed upfront)")

    # Monthly stays the default and is unchanged
    res = client.post(
        "/api/v1/admin/credits/assign-plan",
        headers=_admin(client),
        json={"user_id": uid, "plan_id": "growth"},
    )
    assert res.status_code == 200
    assert "billed upfront" not in res.json()["message"]

    bad = client.post(
        "/api/v1/admin/credits/assign-plan",
        headers=_admin(client),
        json={"user_id": uid, "plan_id": "growth", "billing": "weekly"},
    )
    assert bad.status_code == 422
