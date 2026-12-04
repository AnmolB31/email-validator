import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TEST_DB = Path(__file__).resolve().parents[1] / "test_activity.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["AUTO_CREATE_SCHEMA"] = "true"
os.environ["SMTP_CHECK_ENABLED"] = "false"
os.environ["JWT_SECRET"] = "test-secret-activity"
os.environ["DATA_ENCRYPTION_KEY"] = "test-data-key-activity"
os.environ["WELCOME_CREDITS"] = "20"
os.environ["ACTIVITY_PROVIDER"] = "blended"
os.environ["ENGAGEMENT_WEBHOOK_SECRET"] = "test-webhook-secret"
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


def _user(client: TestClient, email: str) -> dict[str, str]:
    username = email.split("@")[0].replace(".", "_")
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "username": username,
            "password": "Str0ng!Pass9",
            "full_name": "Act",
        },
    )
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_activity_blended_includes_demo_telemetry(client: TestClient):
    headers = _user(client, "act1@example.com")
    res = client.post(
        "/api/v1/services/activity",
        headers=headers,
        json={"email": "person@company.com"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ok"] is True
    assert "activity_score" in body
    assert body["telemetry"] is not None
    assert "opens" in body["telemetry"]
    assert body["provider"] in {"blended", "demo_esp"}


def test_engagement_webhook_then_activity_uses_stored(client: TestClient):
    headers = _user(client, "act2@example.com")
    email = "tracked@example.com"
    wh = client.post(
        "/api/v1/webhooks/engagement",
        headers={"Authorization": "Bearer test-webhook-secret"},
        json={
            "events": [
                {"email": email, "event_type": "open", "source": "sendgrid"},
                {"email": email, "event_type": "open", "source": "sendgrid"},
                {"email": email, "event_type": "click", "source": "sendgrid"},
            ]
        },
    )
    assert wh.status_code == 200, wh.text
    assert wh.json()["saved"] == 3

    res = client.post(
        "/api/v1/services/activity",
        headers=headers,
        json={"email": email},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["telemetry"]["opens"] >= 2
    assert body["telemetry"]["clicks"] >= 1
    assert "sendgrid" in body["telemetry"]["source"]
