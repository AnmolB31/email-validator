"""Admin create / update / delete lifecycle — exercised repeatedly."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TEST_DB = Path(__file__).resolve().parents[1] / "test_admin_user_lifecycle.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["AUTO_CREATE_SCHEMA"] = "true"
os.environ["SMTP_CHECK_ENABLED"] = "false"
os.environ["JWT_SECRET"] = "test-secret-admin-lifecycle"
os.environ["DATA_ENCRYPTION_KEY"] = "test-data-key-admin-lifecycle"
os.environ["PRIVACY_ADMIN_CAN_VIEW_ALL"] = "false"
os.environ["WELCOME_CREDITS"] = "25"
os.environ["SEED_ADMIN_CREDITS"] = "5000"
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

PASSWORD = "Str0ng!Pass9"


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _admin(client: TestClient) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "Admin@12345"},
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _create(
    client: TestClient,
    admin: dict[str, str],
    *,
    email: str,
    username: str,
    full_name: str = "Lifecycle User",
    role: str = "user",
) -> dict:
    res = client.post(
        "/api/v1/admin/users",
        headers=admin,
        json={
            "email": email,
            "username": username,
            "password": PASSWORD,
            "full_name": full_name,
            "role": role,
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["email"] == email.lower()
    assert body["username"] == username.lower()
    assert body["role"] == role
    return body


def _delete(client: TestClient, admin: dict[str, str], user_id: int, reason: str = "test") -> dict:
    res = client.delete(
        f"/api/v1/admin/users/{user_id}?reason={reason}",
        headers=admin,
    )
    assert res.status_code == 200, res.text
    return res.json()


def test_admin_create_requires_unique_email_and_username(client: TestClient):
    admin = _admin(client)
    _create(client, admin, email="uniq1@example.com", username="uniqone")

    dup_email = client.post(
        "/api/v1/admin/users",
        headers=admin,
        json={
            "email": "Uniq1@example.com",
            "username": "uniqtwo",
            "password": PASSWORD,
            "full_name": "Dup Email",
            "role": "user",
        },
    )
    assert dup_email.status_code == 400
    assert "email" in dup_email.json()["detail"].lower()

    dup_user = client.post(
        "/api/v1/admin/users",
        headers=admin,
        json={
            "email": "uniq2@example.com",
            "username": "UniqOne",
            "password": PASSWORD,
            "full_name": "Dup User",
            "role": "user",
        },
    )
    assert dup_user.status_code == 400
    assert "username" in dup_user.json()["detail"].lower()


def test_admin_create_rejects_weak_password(client: TestClient):
    admin = _admin(client)
    res = client.post(
        "/api/v1/admin/users",
        headers=admin,
        json={
            "email": "weakpw@example.com",
            "username": "weakpwuser",
            "password": "Password1",
            "full_name": "Weak Password",
            "role": "user",
        },
    )
    assert res.status_code == 422


def test_admin_update_access_fields(client: TestClient):
    admin = _admin(client)
    user = _create(client, admin, email="upd@example.com", username="upduser", full_name="Before")
    patched = client.patch(
        f"/api/v1/admin/users/{user['id']}",
        headers=admin,
        json={
            "full_name": "After Name",
            "username": "upduser2",
            "is_active": False,
        },
    )
    assert patched.status_code == 200, patched.text
    body = patched.json()
    assert body["full_name"] == "After Name"
    assert body["username"] == "upduser2"
    assert body["is_active"] is False


def test_admin_delete_via_post_alias(client: TestClient):
    admin = _admin(client)
    user = _create(client, admin, email="postdel@example.com", username="postdel")
    res = client.post(
        f"/api/v1/admin/users/{user['id']}/delete?reason=alias",
        headers=admin,
    )
    assert res.status_code == 200, res.text
    assert res.json()["deleted"]["email"] == "postdel@example.com"
    users = client.get("/api/v1/admin/users", headers=admin).json()["items"]
    assert all(u["id"] != user["id"] for u in users)


def test_admin_cannot_delete_self_or_last_admin(client: TestClient):
    admin = _admin(client)
    me = client.get("/api/v1/auth/me", headers=admin).json()
    assert client.delete(f"/api/v1/admin/users/{me['id']}", headers=admin).status_code == 400


def test_create_update_delete_cycle_repeated(client: TestClient):
    """Create → use services → delete → re-create same identity, five times."""
    admin = _admin(client)

    for i in range(5):
        email = f"cycle{i}@example.com"
        username = f"cycleuser{i}"
        user = _create(
            client,
            admin,
            email=email,
            username=username,
            full_name=f"Cycle {i}",
        )
        uid = user["id"]

        # Grant plan + service toggle
        grant = client.put(
            f"/api/v1/admin/users/{uid}/services",
            headers=admin,
            json={"grants": {"verify": True, "bulk": True}},
        )
        assert grant.status_code == 200, grant.text

        plan = client.post(
            "/api/v1/admin/credits/assign-plan",
            headers=admin,
            json={"user_id": uid, "plan_id": "starter", "grant_credits": True},
        )
        assert plan.status_code == 200, plan.text

        login = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": PASSWORD},
        )
        assert login.status_code == 200, login.text
        user_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        assert (
            client.post("/api/v1/verify", headers=user_headers, json={"email": "not-valid"}).status_code
            == 200
        )

        deleted = _delete(client, admin, uid, reason=f"cycle-{i}")
        assert deleted["deleted"]["former_user_id"] == uid
        assert deleted["deleted"]["verification_count"] >= 1

        # Gone from live list
        live = client.get("/api/v1/admin/users", headers=admin).json()["items"]
        assert all(u["email"] != email for u in live)

        # Archive present
        archived = client.get("/api/v1/admin/deleted-users", headers=admin).json()
        assert any(row["email"] == email for row in archived["items"])

        # Old session dead
        assert client.get("/api/v1/auth/me", headers=user_headers).status_code == 401

        # Identity freed — recreate (SQLite may reuse ids; email must work again)
        again = _create(
            client,
            admin,
            email=email,
            username=username,
            full_name=f"Cycle {i} Again",
        )
        assert again["email"] == email
        assert again["username"] == username

        # Clean up recreated account
        _delete(client, admin, again["id"], reason=f"cycle-cleanup-{i}")


def test_analytics_retains_deleted_user_metrics(client: TestClient):
    admin = _admin(client)
    user = _create(client, admin, email="metrics@example.com", username="metricsuser")
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "metrics@example.com", "password": PASSWORD},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    for _ in range(3):
        assert client.post("/api/v1/verify", headers=headers, json={"email": "x"}).status_code == 200

    before = client.get("/api/v1/admin/analytics", headers=admin).json()
    _delete(client, admin, user["id"], reason="metrics-check")
    after = client.get("/api/v1/admin/analytics", headers=admin).json()

    assert after["deleted_users_total"] >= 1
    assert after["verifications_total"] >= before["verifications_total"]
    assert any(row["email"] == "metrics@example.com" for row in after["recent_deletions"])


def test_non_admin_cannot_create_or_delete(client: TestClient):
    admin = _admin(client)
    user = _create(client, admin, email="plain@example.com", username="plainuser")
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "plain@example.com", "password": PASSWORD},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    create = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "email": "hack@example.com",
            "username": "hacker",
            "password": PASSWORD,
            "full_name": "Nope",
            "role": "user",
        },
    )
    assert create.status_code == 403

    delete = client.delete(f"/api/v1/admin/users/{user['id']}", headers=headers)
    assert delete.status_code == 403
