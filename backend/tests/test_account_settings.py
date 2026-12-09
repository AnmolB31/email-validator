"""Account settings: username / name, password, email change, account history, schema."""

import os
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TEST_DB = Path(__file__).resolve().parents[1] / "test_account_settings.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["AUTO_CREATE_SCHEMA"] = "true"
os.environ["SMTP_CHECK_ENABLED"] = "false"
os.environ["JWT_SECRET"] = "test-secret"
os.environ["DATA_ENCRYPTION_KEY"] = "test-data-key"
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

from sqlalchemy import inspect, text  # noqa: E402

from app.main import app  # noqa: E402
from app.models import AccountEvent, User  # noqa: E402
from app.services import email_verification as ev  # noqa: E402

PASSWORD = "Str0ng!Pass9"
NEW_PASSWORD = "N3w!Secret42"


@pytest.fixture
def client(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "require_email_verification", True)
    monkeypatch.setattr(s, "email_verification_cooldown_seconds", 0)
    monkeypatch.setattr(s, "mail_smtp_host", "")
    with TestClient(app) as c:
        yield c


@pytest.fixture
def links(monkeypatch):
    """Capture every verification / email-change token issued."""
    issued: list[str] = []
    real_new = ev._new_link

    def spy(*a, **kw):
        raw = real_new(*a, **kw)
        issued.append(raw)
        return raw

    monkeypatch.setattr(ev, "_new_link", spy)
    return issued


def _uniq(p: str) -> str:
    return f"{p}{uuid.uuid4().hex[:8]}"


def _register(client, email=None):
    email = email or f"{_uniq('s')}@example.com"
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "username": _uniq("u"), "password": PASSWORD, "full_name": "Set User"},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    return email, {"Authorization": f"Bearer {body['access_token']}"}, body


def _verified_user(client, links):
    email, h, body = _register(client)
    assert client.post("/api/v1/auth/verify-email", json={"token": links[-1]}).status_code == 200
    return email, h, body


def _events(user_id: int) -> list[str]:
    db = database.SessionLocal()
    try:
        return [e.event_type for e in db.query(AccountEvent).filter(AccountEvent.user_id == user_id)]
    finally:
        db.close()


# --- profile ---------------------------------------------------------------


def test_profile_shows_account_details_and_history(client, links):
    _, h, body = _verified_user(client, links)
    res = client.get("/api/v1/account/profile", headers=h)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["user"]["id"] == body["user"]["id"]
    assert data["pending_email"] is None
    assert data["last_login_at"] is not None
    kinds = [e["event_type"] for e in data["events"]]
    assert "signup" in kinds and "email_verified" in kinds


def test_change_username_and_name(client, links):
    _, h, _ = _verified_user(client, links)
    new_username = _uniq("Renamed")
    res = client.patch(
        "/api/v1/account/profile", headers=h, json={"username": new_username, "full_name": "New Name"}
    )
    assert res.status_code == 200, res.text
    user = res.json()["user"]
    assert user["username"] == new_username.lower() and user["full_name"] == "New Name"
    assert "username_changed" in _events(user["id"])


def test_username_must_be_unique_and_valid(client, links):
    _, _, other = _register(client)
    _, h, _ = _verified_user(client, links)
    taken = client.patch("/api/v1/account/profile", headers=h, json={"username": other["user"]["username"].upper()})
    assert taken.status_code == 400 and "taken" in taken.json()["detail"]
    bad = client.patch("/api/v1/account/profile", headers=h, json={"username": "1bad name"})
    assert bad.status_code == 422


def test_api_key_cannot_change_account(client, links):
    _, h, _ = _verified_user(client, links)
    key = client.post("/api/v1/account/api-keys", headers=h, json={"name": "k"}).json()["key"]
    res = client.patch("/api/v1/account/profile", headers={"X-API-Key": key}, json={"full_name": "Hacker Name"})
    assert res.status_code == 403


# --- password --------------------------------------------------------------


def test_change_password_requires_current_and_signs_out_other_sessions(client, links):
    email, h, _ = _verified_user(client, links)
    other = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD}).json()
    h_other = {"Authorization": f"Bearer {other['access_token']}"}

    wrong = client.post(
        "/api/v1/account/password", headers=h, json={"current_password": "Wrong!Pass1", "new_password": NEW_PASSWORD}
    )
    assert wrong.status_code == 400 and "incorrect" in wrong.json()["detail"]
    weak = client.post(
        "/api/v1/account/password", headers=h, json={"current_password": PASSWORD, "new_password": "password123"}
    )
    assert weak.status_code == 422
    same = client.post(
        "/api/v1/account/password", headers=h, json={"current_password": PASSWORD, "new_password": PASSWORD}
    )
    assert same.status_code == 400

    ok = client.post(
        "/api/v1/account/password", headers=h, json={"current_password": PASSWORD, "new_password": NEW_PASSWORD}
    )
    assert ok.status_code == 200, ok.text
    assert "1 other session signed out" in ok.json()["message"]
    assert client.get("/api/v1/auth/me", headers=h).status_code == 200  # this device stays signed in
    assert client.get("/api/v1/auth/me", headers=h_other).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": email, "password": NEW_PASSWORD}).status_code == 200
    profile = client.get("/api/v1/account/profile", headers=h).json()
    assert profile["password_changed_at"] is not None


def test_google_only_account_can_set_a_password(client, monkeypatch):
    from app.services.google_auth import GoogleIdentity

    email = f"{_uniq('g')}@gmail.com"
    monkeypatch.setattr(
        "app.api.auth.verify_google_id_token",
        lambda c: GoogleIdentity(sub=_uniq("sub"), email=email, name="G User"),
    )
    body = client.post("/api/v1/auth/google", json={"credential": "x" * 40}).json()
    h = {"Authorization": f"Bearer {body['access_token']}"}
    assert body["user"]["has_password"] is False
    # Email change needs a password first
    res = client.post("/api/v1/account/email", headers=h, json={"new_email": f"{_uniq('n')}@example.com"})
    assert res.status_code == 400 and "Set a password first" in res.json()["detail"]
    res = client.post("/api/v1/account/password", headers=h, json={"new_password": NEW_PASSWORD})
    assert res.status_code == 200 and "set" in res.json()["message"]
    assert client.get("/api/v1/auth/me", headers=h).json()["has_password"] is True
    assert client.post("/api/v1/auth/login", json={"email": email, "password": NEW_PASSWORD}).status_code == 200
    assert "password_set" in _events(body["user"]["id"])


# --- email change ----------------------------------------------------------


def test_email_change_needs_new_address_confirmation(client, links):
    old, h, body = _verified_user(client, links)
    new = f"{_uniq('new')}@example.com"

    no_pw = client.post("/api/v1/account/email", headers=h, json={"new_email": new})
    assert no_pw.status_code == 400
    res = client.post("/api/v1/account/email", headers=h, json={"new_email": new.upper(), "current_password": PASSWORD})
    assert res.status_code == 200, res.text
    data = res.json()
    # Nothing changes until the link is opened
    assert data["pending_email"] == new
    assert data["user"]["email"] == old and data["user"]["email_verified"] is True
    assert client.post("/api/v1/auth/login", json={"email": old, "password": PASSWORD}).status_code == 200

    confirm = client.post("/api/v1/auth/verify-email", json={"token": links[-1]})
    assert confirm.status_code == 200, confirm.text
    assert confirm.json()["email"] == new and confirm.json()["email_verified"] is True
    # Sessions opened under the old address are signed out
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": old, "password": PASSWORD}).status_code == 401
    login = client.post("/api/v1/auth/login", json={"email": new, "password": PASSWORD})
    assert login.status_code == 200
    h2 = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get("/api/v1/account/profile", headers=h2).json()["pending_email"] is None
    assert {"email_change_requested", "email_changed"} <= set(_events(body["user"]["id"]))
    # The old address is free for someone else
    _register(client, email=old)


def test_email_change_rejects_taken_or_same_address(client, links):
    other_email, _, _ = _register(client)
    email, h, _ = _verified_user(client, links)
    taken = client.post("/api/v1/account/email", headers=h, json={"new_email": other_email, "current_password": PASSWORD})
    assert taken.status_code == 400 and "already used" in taken.json()["detail"]
    same = client.post("/api/v1/account/email", headers=h, json={"new_email": email, "current_password": PASSWORD})
    assert same.status_code == 400


def test_address_taken_before_confirmation_is_rejected(client, links):
    _, h, _ = _verified_user(client, links)
    new = f"{_uniq('race')}@example.com"
    client.post("/api/v1/account/email", headers=h, json={"new_email": new, "current_password": PASSWORD})
    token = links[-1]
    _register(client, email=new)  # someone else signs up with it meanwhile
    res = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert res.status_code == 400 and "already used" in res.json()["detail"]


def test_cancel_and_new_request_retire_old_links(client, links):
    _, h, _ = _verified_user(client, links)
    client.post("/api/v1/account/email", headers=h, json={"new_email": f"{_uniq('a')}@example.com", "current_password": PASSWORD})
    first = links[-1]
    second_email = f"{_uniq('b')}@example.com"
    client.post("/api/v1/account/email", headers=h, json={"new_email": second_email, "current_password": PASSWORD})
    second = links[-1]
    assert client.post("/api/v1/auth/verify-email", json={"token": first}).status_code == 400
    assert client.delete("/api/v1/account/email/pending", headers=h).json()["pending_email"] is None
    assert client.post("/api/v1/auth/verify-email", json={"token": second}).status_code == 400


def test_unverified_signup_can_fix_typo_in_email(client, links):
    _, h, body = _register(client)
    fixed = f"{_uniq('fixed')}@example.com"
    res = client.post("/api/v1/account/email", headers=h, json={"new_email": fixed})
    assert res.status_code == 200, res.text
    assert res.json()["user"]["email"] == fixed and res.json()["user"]["email_verified"] is False
    assert client.post("/api/v1/auth/verify-email", json={"token": links[-1]}).status_code == 200
    assert client.get("/api/v1/auth/me", headers=h).json()["email_verified"] is True


def test_email_change_reports_mail_failure(client, links, monkeypatch):
    _, h, _ = _verified_user(client, links)
    monkeypatch.setattr(get_settings(), "mail_smtp_host", "smtp.example.com")
    monkeypatch.setattr(ev, "send_email_now", lambda *a, **k: False)
    monkeypatch.setattr(ev, "send_email", lambda *a, **k: None)
    res = client.post(
        "/api/v1/account/email", headers=h, json={"new_email": f"{_uniq('m')}@example.com", "current_password": PASSWORD}
    )
    assert res.status_code == 502


def test_email_change_mails_new_address_and_notifies_old(client, links, monkeypatch):
    old, h, _ = _verified_user(client, links)
    monkeypatch.setattr(get_settings(), "mail_smtp_host", "smtp.example.com")
    now_sent, bg_sent = [], []
    monkeypatch.setattr(ev, "send_email_now", lambda *a, **k: now_sent.append(a) or True)
    monkeypatch.setattr(ev, "send_email", lambda *a, **k: bg_sent.append(a))
    new = f"{_uniq('mail')}@example.com"
    client.post("/api/v1/account/email", headers=h, json={"new_email": new, "current_password": PASSWORD})
    assert now_sent[0][0] == new and "/verify-email?token=" in now_sent[0][2]
    assert bg_sent[0][0] == old and "token" not in bg_sent[0][2]


# --- schema ----------------------------------------------------------------


def test_schema_has_no_redundant_indexes_and_enforces_foreign_keys():
    insp = inspect(database.engine)
    names = {i["name"] for t in insp.get_table_names() for i in insp.get_indexes(t)}
    for gone in database.REDUNDANT_INDEXES:
        assert gone not in names, gone
    for name, _, _ in database.COMPOSITE_INDEXES:
        assert name in names, name
    assert "ix_account_events_user_created" in names
    with database.engine.connect() as conn:
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1


def test_deleting_user_removes_their_history(client, links):
    _, _, body = _verified_user(client, links)
    uid = body["user"]["id"]
    db = database.SessionLocal()
    try:
        db.delete(db.get(User, uid))
        db.commit()
        assert db.query(AccountEvent).filter(AccountEvent.user_id == uid).count() == 0  # ON DELETE CASCADE
    finally:
        db.close()
