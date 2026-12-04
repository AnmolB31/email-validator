import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TEST_DB = Path(__file__).resolve().parents[1] / "test_service_grants.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["AUTO_CREATE_SCHEMA"] = "true"
os.environ["SMTP_CHECK_ENABLED"] = "false"
os.environ["JWT_SECRET"] = "test-secret-grants"
os.environ["DATA_ENCRYPTION_KEY"] = "test-data-key-grants"
os.environ["PRIVACY_ADMIN_CAN_VIEW_ALL"] = "false"
os.environ["WELCOME_CREDITS"] = "20"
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


def _admin_headers(client: TestClient) -> dict[str, str]:
    admin = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "Admin@12345"},
    )
    assert admin.status_code == 200
    return {"Authorization": f"Bearer {admin.json()['access_token']}"}


def test_admin_cannot_use_verify(client: TestClient):
    headers = _admin_headers(client)
    res = client.post("/api/v1/verify", headers=headers, json={"email": "a@b.com"})
    assert res.status_code == 403
    assert "service providers" in res.json()["detail"].lower()


def test_admin_cannot_use_stats(client: TestClient):
    headers = _admin_headers(client)
    assert client.get("/api/v1/stats", headers=headers).status_code == 403


def test_revoke_verify_blocks_user(client: TestClient):
    user_headers = _register(client, "nogrant@example.com")
    me = client.get("/api/v1/auth/me", headers=user_headers).json()
    admin_headers = _admin_headers(client)

    grants = client.get(f"/api/v1/admin/users/{me['id']}/services", headers=admin_headers)
    assert grants.status_code == 200
    payload = grants.json()["grants"]
    payload["verify"] = False
    payload["bulk"] = False
    updated = client.put(
        f"/api/v1/admin/users/{me['id']}/services",
        headers=admin_headers,
        json={"grants": payload},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["grants"]["verify"] is False

    blocked = client.post(
        "/api/v1/verify",
        headers=user_headers,
        json={"email": "a@b.com"},
    )
    assert blocked.status_code == 403
    assert "not enabled" in blocked.json()["detail"].lower()


def test_credits_me_reflects_grants(client: TestClient):
    user_headers = _register(client, "grantsui@example.com")
    me = client.get("/api/v1/auth/me", headers=user_headers).json()
    admin_headers = _admin_headers(client)

    credits = client.get("/api/v1/credits/me", headers=user_headers)
    assert credits.status_code == 200
    assert credits.json()["service_grants"]["verify"] is True
    assert credits.json()["service_grants"]["scoring"] is True

    grants = client.get(f"/api/v1/admin/users/{me['id']}/services", headers=admin_headers).json()[
        "grants"
    ]
    grants["scoring"] = False
    grants["finder"] = False
    assert (
        client.put(
            f"/api/v1/admin/users/{me['id']}/services",
            headers=admin_headers,
            json={"grants": grants},
        ).status_code
        == 200
    )

    refreshed = client.get("/api/v1/credits/me", headers=user_headers).json()
    assert refreshed["service_grants"]["scoring"] is False
    assert refreshed["service_grants"]["finder"] is False
    assert refreshed["service_grants"]["verify"] is True

    blocked = client.post(
        "/api/v1/services/scoring",
        headers=user_headers,
        json={"email": "score@example.com"},
    )
    assert blocked.status_code == 403
    assert "not enabled" in blocked.json()["detail"].lower()


def test_admin_analytics_and_query(client: TestClient):
    user_headers = _register(client, "analytics@example.com")
    me = client.get("/api/v1/auth/me", headers=user_headers).json()
    admin_headers = _admin_headers(client)

    analytics = client.get("/api/v1/admin/analytics", headers=admin_headers)
    assert analytics.status_code == 200
    body = analytics.json()
    assert body["end_users"] >= 1
    assert "plan_distribution" in body
    assert "insights" in body and len(body["insights"]) >= 1
    assert "credits_burn_14d" in body
    assert len(body["credits_burn_14d"]) == 14
    assert "utilization_rate" in body

    query = client.get(
        f"/api/v1/admin/queries/user?q={me['email']}",
        headers=admin_headers,
    )
    assert query.status_code == 200
    assert query.json()["matched"] is True
    assert query.json()["result"]["user"]["id"] == me["id"]
