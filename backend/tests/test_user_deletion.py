import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TEST_DB = Path(__file__).resolve().parents[1] / "test_user_deletion.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["AUTO_CREATE_SCHEMA"] = "true"
os.environ["SMTP_CHECK_ENABLED"] = "false"
os.environ["JWT_SECRET"] = "test-secret-delete"
os.environ["DATA_ENCRYPTION_KEY"] = "test-data-key-delete"
os.environ["PRIVACY_ADMIN_CAN_VIEW_ALL"] = "false"
os.environ["WELCOME_CREDITS"] = "10"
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


def _admin(client: TestClient) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "Admin@12345"},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _register(client: TestClient, email: str, username: str) -> tuple[dict[str, str], dict]:
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "username": username,
            "password": "Str0ng!Pass9",
            "full_name": "Delete Me",
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]


def test_admin_deletes_user_and_keeps_archive_in_analytics(client: TestClient):
    user_headers, user = _register(client, "gone@example.com", "goneuser")
    assert client.post("/api/v1/verify", headers=user_headers, json={"email": "bad"}).status_code == 200

    admin = _admin(client)
    before = client.get("/api/v1/admin/analytics", headers=admin)
    assert before.status_code == 200
    before_body = before.json()
    assert before_body["end_users"] >= 1
    verifications_before = before_body["verifications_total"]

    deleted = client.delete(
        f"/api/v1/admin/users/{user['id']}?reason=Offboarded",
        headers=admin,
    )
    assert deleted.status_code == 200, deleted.text
    payload = deleted.json()
    assert payload["deleted"]["email"] == "gone@example.com"
    assert payload["deleted"]["username"] == "goneuser"
    assert payload["deleted"]["verification_count"] >= 1
    assert payload["deleted"]["reason"] == "Offboarded"

    # Live user gone
    assert client.get("/api/v1/auth/me", headers=user_headers).status_code == 401
    users = client.get("/api/v1/admin/users", headers=admin).json()["items"]
    assert all(u["email"] != "gone@example.com" for u in users)

    archived = client.get("/api/v1/admin/deleted-users", headers=admin)
    assert archived.status_code == 200
    assert archived.json()["total"] >= 1
    assert any(item["email"] == "gone@example.com" for item in archived.json()["items"])

    analytics = client.get("/api/v1/admin/analytics", headers=admin).json()
    assert analytics["deleted_users_total"] >= 1
    assert analytics["users_ever"] >= analytics["total_users"] + analytics["deleted_users_total"] - 0
    assert analytics["verifications_total"] >= verifications_before
    assert any(row["email"] == "gone@example.com" for row in analytics["recent_deletions"])

    # Username/email freed for re-registration
    again = client.post(
        "/api/v1/auth/register",
        json={
            "email": "gone@example.com",
            "username": "goneuser",
            "password": "Str0ng!Pass9",
            "full_name": "Back Again",
        },
    )
    assert again.status_code == 201, again.text


def test_admin_cannot_delete_self(client: TestClient):
    admin = _admin(client)
    me = client.get("/api/v1/auth/me", headers=admin).json()
    res = client.delete(f"/api/v1/admin/users/{me['id']}", headers=admin)
    assert res.status_code == 400
    assert "own" in res.json()["detail"].lower()


def test_deleted_customers_become_anonymous_after_the_retention_period(client: TestClient):
    from datetime import datetime, timedelta, timezone

    from app.services.retention import purge_expired

    admin = _admin(client)
    for name in ("oldgone", "newgone"):
        headers, user = _register(client, f"{name}@example.com", name)
        client.post("/api/v1/verify", headers=headers, json={"email": "bad"})
        assert client.delete(f"/api/v1/admin/users/{user['id']}?reason={name}", headers=admin).status_code == 200

    db = database.SessionLocal()
    try:
        db.query(models.DeletedUser).filter(models.DeletedUser.username == "oldgone").update(
            {"deleted_at": datetime.now(timezone.utc) - timedelta(days=31)}
        )
        db.commit()
    finally:
        db.close()
    before = client.get("/api/v1/admin/analytics", headers=admin).json()
    purge_expired()

    res = client.get("/api/v1/admin/deleted-users", headers=admin)
    assert "oldgone" not in res.text and "newgone@example.com" in res.text
    old = next(row for row in res.json()["items"] if not row["email"])
    assert old["full_name"] == "" and old["reason"] is None and old["verification_count"] == 1

    after = client.get("/api/v1/admin/analytics", headers=admin).json()
    for key in ("deleted_users_total", "users_ever", "verifications_total"):
        assert after[key] == before[key], key
