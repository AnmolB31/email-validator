"""Email verification at sign-up."""

import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TEST_DB = Path(__file__).resolve().parents[1] / "test_email_verification.db"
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

from app.main import app  # noqa: E402
from app.models import EmailVerificationToken, User  # noqa: E402
from app.services import email_verification as ev  # noqa: E402
from app.services.google_auth import GoogleIdentity  # noqa: E402

PASSWORD = "Str0ng!Pass9"


@pytest.fixture
def client(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "require_email_verification", True)
    monkeypatch.setattr(s, "email_verification_cooldown_seconds", 0)
    monkeypatch.setattr(s, "mail_smtp_host", "")
    with TestClient(app) as c:
        yield c


@pytest.fixture
def tokens(monkeypatch):
    """Capture every verification token issued."""
    issued: list[str] = []
    real = ev.send_verification_email

    def spy(db, user, **kw):
        raw = real(db, user, **kw)
        if raw:
            issued.append(raw)
        return raw

    monkeypatch.setattr(ev, "send_verification_email", spy)
    monkeypatch.setattr("app.api.auth.send_verification_email", spy)
    return issued


def _uniq(p: str) -> str:
    return f"{p}{uuid.uuid4().hex[:8]}"


def _register(client, email=None):
    email = email or f"{_uniq('v')}@example.com"
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "username": _uniq("u"), "password": PASSWORD, "full_name": "New User"},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    return email, {"Authorization": f"Bearer {body['access_token']}"}, body


def test_new_signup_is_unverified_and_services_are_blocked(client, tokens):
    email, h, body = _register(client)
    assert body["user"]["email_verified"] is False
    assert len(tokens) == 1  # email sent at sign-up

    # Can sign in, see own account and balance …
    assert client.get("/api/v1/auth/me", headers=h).status_code == 200
    assert client.get("/api/v1/credits/me", headers=h).status_code == 200
    assert client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200
    # … but no product service
    for method, path, kw in [
        ("post", "/api/v1/verify", {"json": {"email": "a@example.com"}}),
        ("post", "/api/v1/verify/batch", {"json": {"emails": ["a@example.com"]}}),
        ("get", "/api/v1/history", {}),
        ("get", "/api/v1/stats", {}),
        ("get", "/api/v1/bulk", {}),
        ("post", "/api/v1/services/dmarc", {"json": {"domain": "example.com"}}),
        ("get", "/api/v1/account/api-keys", {}),
    ]:
        res = getattr(client, method)(path, headers=h, **kw)
        assert res.status_code == 403, (path, res.text)
        assert "Verify your email" in res.json()["detail"]


def test_link_verifies_and_unlocks_services(client, tokens):
    _, h, _ = _register(client)
    res = client.post("/api/v1/auth/verify-email", json={"token": tokens[-1]})
    assert res.status_code == 200, res.text
    assert res.json()["email_verified"] is True
    assert client.get("/api/v1/auth/me", headers=h).json()["email_verified"] is True
    assert client.post("/api/v1/verify", headers=h, json={"email": "not-an-email"}).status_code == 200
    # Clicking the link again (mail scanners do this) is not an error
    assert client.post("/api/v1/auth/verify-email", json={"token": tokens[-1]}).status_code == 200


def test_unverified_user_cannot_spend_credits_or_get_charged(client, tokens):
    email, h, _ = _register(client)
    before = client.get("/api/v1/credits/me", headers=h).json()["balance"]
    assert client.post("/api/v1/verify", headers=h, json={"email": "x@example.com"}).status_code == 403
    assert client.get("/api/v1/credits/me", headers=h).json()["balance"] == before


def test_resend_issues_new_link_and_retires_old_one(client, tokens):
    _, h, _ = _register(client)
    first = tokens[-1]
    res = client.post("/api/v1/auth/resend-verification", headers=h)
    assert res.status_code == 200
    second = tokens[-1]
    assert first != second
    assert client.post("/api/v1/auth/verify-email", json={"token": first}).status_code == 400
    assert client.post("/api/v1/auth/verify-email", json={"token": second}).status_code == 200
    again = client.post("/api/v1/auth/resend-verification", headers=h)
    assert again.status_code == 200 and "already verified" in again.json()["message"]


def test_resend_cooldown(client, tokens, monkeypatch):
    monkeypatch.setattr(get_settings(), "email_verification_cooldown_seconds", 300)
    _, h, _ = _register(client)  # sign-up email ignores the cooldown…
    res = client.post("/api/v1/auth/resend-verification", headers=h)  # …a resend right after does not
    assert res.status_code == 429


def test_expired_link_rejected(client, tokens):
    _register(client)
    db = database.SessionLocal()
    db.query(EmailVerificationToken).update(
        {EmailVerificationToken.expires_at: datetime.now(timezone.utc) - timedelta(minutes=1)}
    )
    db.commit()
    db.close()
    res = client.post("/api/v1/auth/verify-email", json={"token": tokens[-1]})
    assert res.status_code == 400
    assert "expired" in res.json()["detail"]


def test_link_only_verifies_the_address_it_was_sent_to(client, tokens):
    email, _, _ = _register(client)
    db = database.SessionLocal()
    db.query(User).filter(User.email == email).update({User.email: f"{_uniq('changed')}@example.com"})
    db.commit()
    db.close()
    assert client.post("/api/v1/auth/verify-email", json={"token": tokens[-1]}).status_code == 400


def test_bogus_token_rejected(client):
    assert client.post("/api/v1/auth/verify-email", json={"token": "x" * 43}).status_code == 400


def test_password_reset_counts_as_verification(client, tokens, monkeypatch):
    from app.services import password_reset

    monkeypatch.setattr(get_settings(), "password_reset_cooldown_seconds", 0)
    email, _, _ = _register(client)
    db = database.SessionLocal()
    raw = password_reset.request_password_reset(db, email)
    db.close()
    assert client.post("/api/v1/auth/reset-password", json={"token": raw, "password": "N3w!Secret42"}).status_code == 200
    login = client.post("/api/v1/auth/login", json={"email": email, "password": "N3w!Secret42"}).json()
    assert login["user"]["email_verified"] is True


def test_google_signup_is_verified_immediately(client, monkeypatch):
    email = f"{_uniq('g')}@gmail.com"
    monkeypatch.setattr(
        "app.api.auth.verify_google_id_token",
        lambda c: GoogleIdentity(sub=_uniq("sub"), email=email, name="G User"),
    )
    body = client.post("/api/v1/auth/google", json={"credential": "x" * 40}).json()
    assert body["user"]["email_verified"] is True
    h = {"Authorization": f"Bearer {body['access_token']}"}
    assert client.post("/api/v1/verify", headers=h, json={"email": "not-an-email"}).status_code == 200


def test_google_sign_in_verifies_pending_account(client, tokens, monkeypatch):
    email, _, _ = _register(client)
    monkeypatch.setattr(
        "app.api.auth.verify_google_id_token",
        lambda c: GoogleIdentity(sub=_uniq("sub"), email=email, name="New User"),
    )
    body = client.post("/api/v1/auth/google", json={"credential": "x" * 40}).json()
    assert body["user"]["email_verified"] is True
    # The pending link was retired; opening it now just confirms the account is verified
    late = client.post("/api/v1/auth/verify-email", json={"token": tokens[-1]})
    assert late.status_code == 200 and late.json()["email_verified"] is True
    db = database.SessionLocal()
    assert db.query(EmailVerificationToken).filter(EmailVerificationToken.used_at.is_(None)).filter(
        EmailVerificationToken.email == email
    ).count() == 0
    db.close()


def _admin_headers(client):
    tok = client.post(
        "/api/v1/auth/login", json={"email": "admin@example.com", "password": "Admin@12345"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_seed_admin_and_admin_created_users_are_verified(client):
    ah = _admin_headers(client)
    assert client.get("/api/v1/auth/me", headers=ah).json()["email_verified"] is True
    res = client.post(
        "/api/v1/admin/users",
        headers=ah,
        json={"email": f"{_uniq('a')}@example.com", "username": _uniq("adm"), "password": PASSWORD,
              "full_name": "Made By Admin", "role": "user"},
    )
    assert res.status_code == 201, res.text
    assert res.json()["email_verified"] is True


def test_admin_can_verify_a_user_manually(client, tokens):
    _, h, body = _register(client)
    ah = _admin_headers(client)
    res = client.patch(f"/api/v1/admin/users/{body['user']['id']}", headers=ah, json={"email_verified": True})
    assert res.status_code == 200 and res.json()["email_verified"] is True
    assert client.post("/api/v1/verify", headers=h, json={"email": "not-an-email"}).status_code == 200


def test_gate_off_marks_signups_verified(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "require_email_verification", False)
    _, h, body = _register(client)
    assert body["user"]["email_verified"] is True
    assert client.post("/api/v1/verify", headers=h, json={"email": "not-an-email"}).status_code == 200


def test_verification_email_contains_link(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "mail_smtp_host", "smtp.example.com")
    sent = []
    monkeypatch.setattr(ev, "send_email", lambda *a, **k: sent.append(a))
    email, _, _ = _register(client)
    assert len(sent) == 1
    to, subject, text, html = sent[0]
    assert to == email and "Verify" in subject
    assert "/verify-email?token=" in text and "Verify email address" in html


def test_resend_reports_smtp_failure(client, monkeypatch):
    _, h, _ = _register(client)
    monkeypatch.setattr(get_settings(), "mail_smtp_host", "smtp.example.com")
    monkeypatch.setattr(ev, "send_email_now", lambda *a, **k: False)
    res = client.post("/api/v1/auth/resend-verification", headers=h)
    assert res.status_code == 502
    assert "could not send" in res.json()["detail"]
    monkeypatch.setattr(ev, "send_email_now", lambda *a, **k: True)
    assert client.post("/api/v1/auth/resend-verification", headers=h).status_code == 200
