"""Customers are never charged for failed requests; responses stay consistent."""

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TEST_DB = Path(__file__).resolve().parents[1] / "test_billing_fairness.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["AUTO_CREATE_SCHEMA"] = "true"
os.environ["SMTP_CHECK_ENABLED"] = "false"
os.environ["JWT_SECRET"] = "test-secret-billing"
os.environ["DATA_ENCRYPTION_KEY"] = "test-data-key-billing"
os.environ["WELCOME_CREDITS"] = "20"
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
import app.api.services as services_api  # noqa: E402
import app.api.verify as verify_api  # noqa: E402


@pytest.fixture(autouse=True)
def _settings():
    os.environ["WELCOME_CREDITS"] = "20"
    os.environ["SMTP_CHECK_ENABLED"] = "false"
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _register(client: TestClient, name: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"{name}@example.com",
            "username": name,
            "password": "Str0ng!Pass9",
            "full_name": "Billing Tester",
        },
    )
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _balance(client: TestClient, headers: dict[str, str]) -> int:
    return client.get("/api/v1/credits/me", headers=headers).json()["balance"]


@pytest.mark.parametrize(
    "path,body",
    [
        ("/api/v1/services/server-test", {"domain": "not a domain!!"}),
        ("/api/v1/services/dmarc", {"domain": "not a domain!!"}),
        ("/api/v1/services/blacklist", {"target": "not a target!!"}),
        ("/api/v1/services/finder", {"first_name": "1", "last_name": "2", "domain": "x"}),
    ],
)
def test_bad_input_is_refunded(client: TestClient, path: str, body: dict):
    h = _register(client, "bad" + str(abs(hash(path)) % 100000))
    before = _balance(client, h)
    res = client.post(path, headers=h, json=body)
    assert res.status_code == 400, res.text
    assert _balance(client, h) == before

    ledger = client.get("/api/v1/credits/ledger", headers=h).json()["items"]
    assert ledger[0]["service_key"] == "refund_failed"
    assert sum(item["delta"] for item in ledger[:2]) == 0


def test_server_error_during_verify_is_refunded(client: TestClient, monkeypatch):
    h = _register(client, "crashverify")
    before = _balance(client, h)

    def boom(*_a, **_kw):
        raise RuntimeError("resolver exploded")

    monkeypatch.setattr(verify_api, "validate_email_address", boom)
    no_raise = TestClient(app, raise_server_exceptions=False)
    res = no_raise.post("/api/v1/verify", headers=h, json={"email": "a@example.com"})
    assert res.status_code == 500
    assert _balance(client, h) == before


def test_scoring_matches_verify_and_applies_rules(client: TestClient):
    h = _register(client, "scoringrules")
    assert client.post(
        "/api/v1/account/rules", headers=h, json={"value": "blocked.example", "kind": "block"}
    ).status_code == 201

    v = client.post("/api/v1/verify", headers=h, json={"email": "x@blocked.example"}).json()
    s = client.post("/api/v1/services/scoring", headers=h, json={"email": "x@blocked.example"}).json()

    assert s["status"] == v["status"] == "invalid"
    for field in ("confidence", "catch_all_score", "sub_status", "send_recommendation"):
        assert s[field] == v[field], field


def test_session_ip_ignores_spoofed_forwarded_for(client: TestClient):
    from app.database import SessionLocal
    from app.models import AuthSession, User

    res = client.post(
        "/api/v1/auth/register",
        headers={"X-Forwarded-For": "6.6.6.6"},
        json={
            "email": "spoof@example.com",
            "username": "spoofer",
            "password": "Str0ng!Pass9",
            "full_name": "Spoof Tester",
        },
    )
    assert res.status_code == 201
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == "spoof@example.com").one()
        session = db.query(AuthSession).filter(AuthSession.user_id == user.id).one()
        assert session.ip_address != "6.6.6.6"
    finally:
        db.close()


def test_engagement_webhook_rejects_wrong_secret(client: TestClient):
    body = {"events": [{"email": "a@example.com", "event_type": "open"}]}
    res = client.post(
        "/api/v1/webhooks/engagement", headers={"X-Webhook-Secret": "wrong"}, json=body
    )
    assert res.status_code == 401
    ok = client.post(
        "/api/v1/webhooks/engagement",
        headers={"X-Webhook-Secret": get_settings().engagement_webhook_secret},
        json=body,
    )
    assert ok.status_code == 200
    assert ok.json()["saved"] == 1


@pytest.mark.parametrize(
    "path,module", [("/api/v1/verify", verify_api), ("/api/v1/services/scoring", services_api)]
)
def test_unknown_refund_keeps_the_email_out_of_credit_history(client, monkeypatch, path, module):
    h = _register(client, "unk" + path.rsplit("/", 1)[-1])
    before = _balance(client, h)
    real = module.validate_email_address

    def unknown(email):
        result = real(email)
        result.status = "unknown"
        return result

    monkeypatch.setattr(module, "validate_email_address", unknown)
    email = "a" * 60 + "@secret-client.example"
    assert client.post(path, headers=h, json={"email": email}).json()["status"] == "unknown"
    assert _balance(client, h) == before

    ledger = client.get("/api/v1/credits/ledger", headers=h)
    assert ledger.json()["items"][0]["service_key"] == "refund_unknown"
    assert "secret-client" not in ledger.text
