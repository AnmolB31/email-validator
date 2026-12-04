import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TEST_DB = Path(__file__).resolve().parents[1] / "test_auth_rbac.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["AUTO_CREATE_SCHEMA"] = "true"
os.environ["SMTP_CHECK_ENABLED"] = "false"
os.environ["JWT_SECRET"] = "test-secret"
os.environ["DATA_ENCRYPTION_KEY"] = "test-data-key"
os.environ["PRIVACY_ADMIN_CAN_VIEW_ALL"] = "false"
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


def _auth_header(client: TestClient, email: str, password: str) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    assert res.json().get("session_id")
    return {"Authorization": f"Bearer {token}"}


def test_seed_admin_login(client: TestClient):
    headers = _auth_header(client, "admin@example.com", "Admin@12345")
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["role"] == "admin"


def test_sessions_are_unique_per_login(client: TestClient):
    a = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "Admin@12345"},
    ).json()
    b = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "Admin@12345"},
    ).json()
    assert a["session_id"] != b["session_id"]
    assert a["access_token"] != b["access_token"]


def test_user_data_isolation(client: TestClient):
    u1 = client.post(
        "/api/v1/auth/register",
        json={
            "email": "alice@example.com",
            "username": "alice",
            "password": "Str0ng!Pass9",
            "full_name": "Alice",
        },
    )
    u2 = client.post(
        "/api/v1/auth/register",
        json={
            "email": "bob@example.com",
            "username": "bob",
            "password": "Str0ng!Pass9",
            "full_name": "Bob",
        },
    )
    h1 = {"Authorization": f"Bearer {u1.json()['access_token']}"}
    h2 = {"Authorization": f"Bearer {u2.json()['access_token']}"}

    assert client.post("/api/v1/verify", headers=h1, json={"email": "not-an-email"}).status_code == 200
    assert client.post("/api/v1/verify", headers=h2, json={"email": "also-bad"}).status_code == 200

    hist1 = client.get("/api/v1/history", headers=h1).json()
    hist2 = client.get("/api/v1/history", headers=h2).json()
    assert hist1["total"] == 1
    assert hist2["total"] == 1
    assert hist1["items"][0]["email"] == "not-an-email"
    assert hist2["items"][0]["email"] == "also-bad"


def test_emails_encrypted_at_rest(client: TestClient):
    from sqlalchemy import text

    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "carol@example.com",
            "username": "carol",
            "password": "Str0ng!Pass9",
            "full_name": "Carol",
        },
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    client.post("/api/v1/verify", headers=headers, json={"email": "secret-user@domain.test"})

    with database.engine.connect() as conn:
        raw = conn.execute(text("SELECT original_email FROM verifications ORDER BY id DESC LIMIT 1")).scalar()
    assert raw is not None
    assert "secret-user@domain.test" not in raw
    assert str(raw).startswith("enc:v1:")


def test_logout_revokes_session(client: TestClient):
    headers = _auth_header(client, "admin@example.com", "Admin@12345")
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_user_cannot_list_users(client: TestClient):
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "dave@example.com",
            "username": "dave",
            "password": "Str0ng!Pass9",
            "full_name": "Dave",
        },
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    assert client.get("/api/v1/admin/users", headers=headers).status_code == 403


def test_unauthenticated_verify_rejected(client: TestClient):
    assert client.post("/api/v1/verify", json={"email": "a@b.com"}).status_code == 401


def test_register_requires_strong_password_and_unique_identity(client: TestClient):
    weak = client.post(
        "/api/v1/auth/register",
        json={
            "email": "weak@example.com",
            "username": "weakuser",
            "password": "Password1",
            "full_name": "Weak User",
        },
    )
    assert weak.status_code == 422

    first = client.post(
        "/api/v1/auth/register",
        json={
            "email": "unique1@example.com",
            "username": "uniqueuser",
            "password": "Str0ng!Pass9",
            "full_name": "Unique One",
        },
    )
    assert first.status_code == 201, first.text
    assert first.json()["user"]["username"] == "uniqueuser"

    dup_email = client.post(
        "/api/v1/auth/register",
        json={
            "email": "Unique1@example.com",
            "username": "uniqueuser2",
            "password": "Str0ng!Pass9",
            "full_name": "Unique Two",
        },
    )
    assert dup_email.status_code == 400
    assert "email" in dup_email.json()["detail"].lower()

    dup_username = client.post(
        "/api/v1/auth/register",
        json={
            "email": "unique2@example.com",
            "username": "UniqueUser",
            "password": "Str0ng!Pass9",
            "full_name": "Unique Three",
        },
    )
    assert dup_username.status_code == 400
    assert "username" in dup_username.json()["detail"].lower()
