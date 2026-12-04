import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TEST_DB = Path(__file__).resolve().parents[1] / "test_credits.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["AUTO_CREATE_SCHEMA"] = "true"
os.environ["SMTP_CHECK_ENABLED"] = "false"
os.environ["JWT_SECRET"] = "test-secret-credits"
os.environ["DATA_ENCRYPTION_KEY"] = "test-data-key-credits"
os.environ["PRIVACY_ADMIN_CAN_VIEW_ALL"] = "false"
os.environ["WELCOME_CREDITS"] = "5"
os.environ["SEED_ADMIN_CREDITS"] = "1000"
os.environ["SEED_ADMIN_EMAIL"] = "admin@example.com"
os.environ["SEED_ADMIN_PASSWORD"] = "Admin@12345"

from app.config import get_settings  # noqa: E402

get_settings.cache_clear()

import app.database as database  # noqa: E402
from app.database import Base, create_db_engine, seed_default_admin  # noqa: E402
from app import models  # noqa: E402, F401
from app.services import privacy as privacy_mod  # noqa: E402

privacy_mod._fernet.cache_clear()

if TEST_DB.exists():
    TEST_DB.unlink()

database.engine = create_db_engine()
database.SessionLocal.configure(bind=database.engine)
Base.metadata.drop_all(bind=database.engine)
Base.metadata.create_all(bind=database.engine)
seed_default_admin()

from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def _credits_settings():
    os.environ["WELCOME_CREDITS"] = "5"
    os.environ["SEED_ADMIN_CREDITS"] = "1000"
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _register(client: TestClient, email: str) -> dict[str, str]:
    username = email.split("@")[0].replace(".", "_")
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "username": username,
            "password": "Str0ng!Pass9",
            "full_name": "Tester",
        },
    )
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_welcome_credits_and_isolation(client: TestClient):
    h1 = _register(client, "cred1@example.com")
    h2 = _register(client, "cred2@example.com")
    b1 = client.get("/api/v1/credits/me", headers=h1).json()["balance"]
    b2 = client.get("/api/v1/credits/me", headers=h2).json()["balance"]
    assert b1 == 5
    assert b2 == 5

    assert client.post("/api/v1/verify", headers=h1, json={"email": "bad"}).status_code == 200
    assert client.get("/api/v1/credits/me", headers=h1).json()["balance"] == 4
    assert client.get("/api/v1/credits/me", headers=h2).json()["balance"] == 5


def test_hard_stop_when_out_of_credits(client: TestClient):
    headers = _register(client, "broke@example.com")
    for i in range(5):
        assert (
            client.post("/api/v1/verify", headers=headers, json={"email": f"x{i}"}).status_code
            == 200
        )
    assert client.get("/api/v1/credits/me", headers=headers).json()["balance"] == 0
    res = client.post("/api/v1/verify", headers=headers, json={"email": "nomore"})
    assert res.status_code == 402
    assert "Out of credits" in res.json()["detail"]


def test_admin_grant_restores_service(client: TestClient):
    user_headers = _register(client, "needtopup@example.com")
    for i in range(5):
        client.post("/api/v1/verify", headers=user_headers, json={"email": f"z{i}"})
    assert client.post("/api/v1/verify", headers=user_headers, json={"email": "x"}).status_code == 402

    admin = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "Admin@12345"},
    )
    assert admin.status_code == 200
    admin_headers = {"Authorization": f"Bearer {admin.json()['access_token']}"}
    me = client.get("/api/v1/auth/me", headers=user_headers).json()
    grant = client.post(
        "/api/v1/admin/credits/grant",
        headers=admin_headers,
        json={"user_id": me["id"], "amount": 10, "note": "Test top-up"},
    )
    assert grant.status_code == 200, grant.text
    assert grant.json()["balance"] == 10
    assert client.post("/api/v1/verify", headers=user_headers, json={"email": "ok"}).status_code == 200


def test_admin_can_grant_50000_credits_for_bulk_testing(client: TestClient):
    user_headers = _register(client, "bulkcreditstest@example.com")
    user = client.get("/api/v1/auth/me", headers=user_headers).json()
    admin = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "Admin@12345"},
    )
    admin_headers = {"Authorization": f"Bearer {admin.json()['access_token']}"}

    grant = client.post(
        "/api/v1/admin/credits/grant",
        headers=admin_headers,
        json={
            "user_id": user["id"],
            "amount": 50_000,
            "note": "50k bulk test credits",
        },
    )

    assert grant.status_code == 200, grant.text
    assert grant.json()["balance"] == 50_005
    ledger = client.get("/api/v1/credits/ledger", headers=user_headers).json()
    assert ledger["balance"] == 50_005
    assert ledger["items"][0]["delta"] == 50_000
    assert ledger["items"][0]["service_key"] == "admin_grant"


def test_bulk_rejected_when_short_on_credits(client: TestClient):
    headers = _register(client, "bulkshort@example.com")
    # welcome 5 credits; 6 unique emails need 6 credits
    csv_body = "email\n" + "\n".join(f"u{i}@example.com" for i in range(6))
    res = client.post(
        "/api/v1/bulk",
        headers=headers,
        files={"file": ("demo.csv", csv_body.encode("utf-8"), "text/csv")},
    )
    assert res.status_code == 402
    assert client.get("/api/v1/credits/me", headers=headers).json()["balance"] == 5


def test_credits_me_includes_plans(client: TestClient):
    headers = _register(client, "plans@example.com")
    me = client.get("/api/v1/credits/me", headers=headers).json()
    assert me["plan"] == "free"
    assert me["refund_unknown"] is True
    assert me["service_grants"]["verify"] is True
    assert {p["id"] for p in me["plans"]} == {"free", "starter", "growth", "business"}
    assert {p["id"] for p in me["packs"]} == {
        "topup_100",
        "topup_500",
        "topup_2000",
        "topup_10000",
    }


def test_admin_assign_plan_grants_monthly_credits(client: TestClient):
    user_headers = _register(client, "upgrade@example.com")
    me = client.get("/api/v1/auth/me", headers=user_headers).json()
    assert me["plan"] == "free"

    admin = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "Admin@12345"},
    )
    admin_headers = {"Authorization": f"Bearer {admin.json()['access_token']}"}
    assign = client.post(
        "/api/v1/admin/credits/assign-plan",
        headers=admin_headers,
        json={"user_id": me["id"], "plan_id": "starter", "grant_credits": True},
    )
    assert assign.status_code == 200, assign.text
    body = assign.json()
    assert body["plan"] == "starter"
    # welcome 5 + starter 2000
    assert body["balance"] == 2005

    credits = client.get("/api/v1/credits/me", headers=user_headers).json()
    assert credits["plan"] == "starter"
    assert credits["balance"] == 2005


def test_unknown_verify_is_refunded(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    from datetime import datetime, timezone

    from app.services.validator import ValidationResult

    headers = _register(client, "unknownrefund@example.com")
    before = client.get("/api/v1/credits/me", headers=headers).json()["balance"]

    fake = ValidationResult(
        email="maybe@example.com",
        normalized_email="maybe@example.com",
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

    monkeypatch.setattr("app.api.verify.validate_email_address", lambda _email: fake)
    res = client.post(
        "/api/v1/verify",
        headers=headers,
        json={"email": "maybe@example.com"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "unknown"
    after = client.get("/api/v1/credits/me", headers=headers).json()["balance"]
    assert after == before

    ledger = client.get("/api/v1/credits/ledger", headers=headers).json()["items"]
    reasons = [row["reason"] for row in ledger]
    assert any("Refund: unknown" in r for r in reasons)
