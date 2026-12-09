"""Sign in with Google + forgot / reset password."""

import os
import time
import uuid
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

TEST_DB = Path(__file__).resolve().parents[1] / "test_google_reset.db"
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
from app.services import google_auth, password_reset  # noqa: E402
from app.services.google_auth import GoogleAuthError, GoogleIdentity  # noqa: E402

CLIENT_ID = "test-client.apps.googleusercontent.com"
PASSWORD = "Str0ng!Pass9"
NEW_PASSWORD = "N3w!Secret42"


@pytest.fixture
def client(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "google_client_id", CLIENT_ID)
    monkeypatch.setattr(settings, "password_reset_cooldown_seconds", 0)
    monkeypatch.setattr(settings, "require_email_verification", True)
    monkeypatch.setattr(settings, "mail_smtp_host", "")
    with TestClient(app) as c:
        yield c


def _uniq(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:8]}"


def _register(client: TestClient, email: str) -> dict:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "username": _uniq("u"), "password": PASSWORD, "full_name": "Test User"},
    )
    assert res.status_code == 201, res.text
    return res.json()


def _fake_google(monkeypatch, identity: GoogleIdentity | Exception):
    def fake(credential: str):
        if isinstance(identity, Exception):
            raise identity
        return identity

    monkeypatch.setattr("app.api.auth.verify_google_id_token", fake)


# --------------------------------------------------------------------------- #
# Google
# --------------------------------------------------------------------------- #


def test_auth_config_exposes_google_client_id(client):
    res = client.get("/api/v1/auth/config")
    assert res.status_code == 200
    assert res.json()["google_client_id"] == CLIENT_ID


def test_google_sign_up_creates_user_with_wallet(client, monkeypatch):
    email = f"{_uniq('g')}@gmail.com"
    _fake_google(monkeypatch, GoogleIdentity(sub=_uniq("sub"), email=email, name="José Pérez"))
    res = client.post("/api/v1/auth/google", json={"credential": "x" * 40})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["user"]["email"] == email
    assert body["user"]["role"] == "user"
    assert body["user"]["username"]
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    assert client.get("/api/v1/credits/me", headers=headers).json()["balance"] > 0
    # A Google-only account has no usable password
    assert client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD}).status_code == 401


def test_google_sign_in_is_idempotent(client, monkeypatch):
    ident = GoogleIdentity(sub=_uniq("sub"), email=f"{_uniq('g')}@gmail.com", name="Same Person")
    _fake_google(monkeypatch, ident)
    a = client.post("/api/v1/auth/google", json={"credential": "x" * 40}).json()
    b = client.post("/api/v1/auth/google", json={"credential": "x" * 40}).json()
    assert a["user"]["id"] == b["user"]["id"]
    assert b["notice"] is None


def test_google_links_unverified_account_and_disables_old_password(client, monkeypatch):
    """Someone may have registered this address before its owner: their
    password must not survive the owner signing in with Google."""
    email = f"{_uniq('link')}@example.com"
    reg = _register(client, email)
    old_headers = {"Authorization": f"Bearer {reg['access_token']}"}

    _fake_google(monkeypatch, GoogleIdentity(sub=_uniq("sub"), email=email, name="Test User"))
    res = client.post("/api/v1/auth/google", json={"credential": "x" * 40})
    assert res.status_code == 200
    assert res.json()["user"]["id"] == reg["user"]["id"]
    assert res.json()["notice"]
    # The pre-existing password and sessions no longer work
    assert client.get("/api/v1/auth/me", headers=old_headers).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD}).status_code == 401


def test_google_links_verified_account_and_keeps_password(client, monkeypatch):
    from datetime import datetime, timezone

    from app.models import User

    email = f"{_uniq('verified')}@example.com"
    reg = _register(client, email)
    db = database.SessionLocal()
    db.query(User).filter(User.email == email).update({User.email_verified_at: datetime.now(timezone.utc)})
    db.commit()
    db.close()
    old_headers = {"Authorization": f"Bearer {reg['access_token']}"}

    _fake_google(monkeypatch, GoogleIdentity(sub=_uniq("sub"), email=email, name="Test User"))
    res = client.post("/api/v1/auth/google", json={"credential": "x" * 40})
    assert res.status_code == 200
    assert res.json()["notice"] is None
    assert res.json()["user"]["google_linked"] is True
    assert res.json()["user"]["has_password"] is True
    assert client.get("/api/v1/auth/me", headers=old_headers).status_code == 200
    assert client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200


def test_google_rejects_different_google_account_for_linked_email(client, monkeypatch):
    email = f"{_uniq('g')}@gmail.com"
    _fake_google(monkeypatch, GoogleIdentity(sub=_uniq("a"), email=email, name="A"))
    assert client.post("/api/v1/auth/google", json={"credential": "x" * 40}).status_code == 200
    _fake_google(monkeypatch, GoogleIdentity(sub=_uniq("b"), email=email, name="B"))
    assert client.post("/api/v1/auth/google", json={"credential": "x" * 40}).status_code == 409


def test_google_invalid_credential_is_401(client, monkeypatch):
    _fake_google(monkeypatch, GoogleAuthError("Invalid Google credential"))
    res = client.post("/api/v1/auth/google", json={"credential": "x" * 40})
    assert res.status_code == 401
    assert res.json()["detail"] == "Invalid Google credential"


def test_google_disabled_user_cannot_sign_in(client, monkeypatch):
    from app.models import User

    email = f"{_uniq('off')}@example.com"
    _register(client, email)
    db = database.SessionLocal()
    db.query(User).filter(User.email == email).update({User.is_active: False})
    db.commit()
    db.close()
    _fake_google(monkeypatch, GoogleIdentity(sub=_uniq("sub"), email=email, name="Off"))
    assert client.post("/api/v1/auth/google", json={"credential": "x" * 40}).status_code == 403


# Real signature verification with a locally generated key ------------------


class _FakeJwkClient:
    def __init__(self, public_key):
        self._key = public_key

    def get_signing_key_from_jwt(self, token):
        return type("K", (), {"key": self._key})()


@pytest.fixture
def signer(monkeypatch):
    monkeypatch.setattr(get_settings(), "google_client_id", CLIENT_ID)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(google_auth, "_client", lambda: _FakeJwkClient(key.public_key()))

    def sign(**overrides):
        now = int(time.time())
        claims = {
            "iss": "https://accounts.google.com",
            "aud": CLIENT_ID,
            "sub": "1234567890",
            "email": "Person@Gmail.com",
            "email_verified": True,
            "name": "Person",
            "iat": now,
            "exp": now + 600,
        }
        claims.update(overrides)
        claims = {k: v for k, v in claims.items() if v is not None}
        return jwt.encode(claims, key, algorithm="RS256")

    return sign


def test_verify_valid_google_token(signer):
    ident = google_auth.verify_google_id_token(signer())
    assert ident.sub == "1234567890"
    assert ident.email == "person@gmail.com"


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"aud": "someone-else.apps.googleusercontent.com"}, "Invalid Google credential"),
        ({"iss": "https://evil.example.com"}, "issuer"),
        ({"email_verified": False}, "not verified"),
        ({"exp": int(time.time()) - 3600, "iat": int(time.time()) - 7200}, "expired"),
        ({"email": None}, "email"),
    ],
)
def test_verify_rejects_bad_google_tokens(signer, overrides, message):
    with pytest.raises(GoogleAuthError, match=message):
        google_auth.verify_google_id_token(signer(**overrides))


def test_verify_requires_configured_client_id(signer, monkeypatch):
    monkeypatch.setattr(get_settings(), "google_client_id", "")
    with pytest.raises(GoogleAuthError, match="not configured"):
        google_auth.verify_google_id_token(signer())


# --------------------------------------------------------------------------- #
# Forgot / reset password
# --------------------------------------------------------------------------- #


def _request_token(monkeypatch, client, email: str) -> str | None:
    captured: dict[str, str | None] = {}
    real = password_reset.request_password_reset

    def spy(db, e, *, ip=None):
        captured["token"] = real(db, e, ip=ip)
        return captured["token"]

    monkeypatch.setattr("app.api.auth.request_password_reset", spy)
    res = client.post("/api/v1/auth/forgot-password", json={"email": email})
    assert res.status_code == 200
    return captured.get("token")


def test_forgot_password_same_answer_for_unknown_email(client):
    known = f"{_uniq('k')}@example.com"
    _register(client, known)
    a = client.post("/api/v1/auth/forgot-password", json={"email": known})
    b = client.post("/api/v1/auth/forgot-password", json={"email": f"{_uniq('nobody')}@example.com"})
    assert a.status_code == b.status_code == 200
    assert a.json() == b.json()


def test_full_password_reset_flow(client, monkeypatch):
    email = f"{_uniq('reset')}@example.com"
    reg = _register(client, email)
    old_headers = {"Authorization": f"Bearer {reg['access_token']}"}

    token = _request_token(monkeypatch, client, email)
    assert token
    assert client.post("/api/v1/auth/reset-password/verify", json={"token": token}).status_code == 200

    res = client.post("/api/v1/auth/reset-password", json={"token": token, "password": NEW_PASSWORD})
    assert res.status_code == 200, res.text

    # Old sessions are revoked, old password fails, new one works
    assert client.get("/api/v1/auth/me", headers=old_headers).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": email, "password": NEW_PASSWORD}).status_code == 200

    # Single use
    again = client.post("/api/v1/auth/reset-password", json={"token": token, "password": "An0ther!Pass1"})
    assert again.status_code == 400


def test_new_reset_request_invalidates_older_link(client, monkeypatch):
    email = f"{_uniq('two')}@example.com"
    _register(client, email)
    first = _request_token(monkeypatch, client, email)
    second = _request_token(monkeypatch, client, email)
    assert first and second and first != second
    assert client.post("/api/v1/auth/reset-password/verify", json={"token": first}).status_code == 400
    assert client.post("/api/v1/auth/reset-password/verify", json={"token": second}).status_code == 200


def test_expired_reset_token_rejected(client, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app.models import PasswordResetToken

    email = f"{_uniq('exp')}@example.com"
    _register(client, email)
    token = _request_token(monkeypatch, client, email)
    db = database.SessionLocal()
    db.query(PasswordResetToken).update(
        {PasswordResetToken.expires_at: datetime.now(timezone.utc) - timedelta(minutes=1)}
    )
    db.commit()
    db.close()
    res = client.post("/api/v1/auth/reset-password", json={"token": token, "password": NEW_PASSWORD})
    assert res.status_code == 400
    assert "expired" in res.json()["detail"]


def test_reset_enforces_password_policy(client, monkeypatch):
    email = f"{_uniq('weak')}@example.com"
    _register(client, email)
    token = _request_token(monkeypatch, client, email)
    res = client.post("/api/v1/auth/reset-password", json={"token": token, "password": "sunshine2024"})
    assert res.status_code == 422


def test_reset_cooldown_throttles_repeat_requests(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "password_reset_cooldown_seconds", 300)
    email = f"{_uniq('cool')}@example.com"
    _register(client, email)
    assert _request_token(monkeypatch, client, email)
    assert _request_token(monkeypatch, client, email) is None


def test_google_only_account_can_set_password_via_reset(client, monkeypatch):
    email = f"{_uniq('gonly')}@gmail.com"
    _fake_google(monkeypatch, GoogleIdentity(sub=_uniq("sub"), email=email, name="G Only"))
    assert client.post("/api/v1/auth/google", json={"credential": "x" * 40}).status_code == 200
    token = _request_token(monkeypatch, client, email)
    assert client.post("/api/v1/auth/reset-password", json={"token": token, "password": NEW_PASSWORD}).status_code == 200
    assert client.post("/api/v1/auth/login", json={"email": email, "password": NEW_PASSWORD}).status_code == 200


def test_reset_email_is_sent_when_mail_configured(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "mail_smtp_host", "smtp.example.com")
    sent: list[tuple] = []
    monkeypatch.setattr(password_reset, "send_email", lambda *a, **k: sent.append(a))
    email = f"{_uniq('mail')}@example.com"
    _register(client, email)
    token = _request_token(monkeypatch, client, email)
    assert len(sent) == 1
    to, subject, text, html = sent[0]
    assert to == email
    assert f"/reset-password?token={token}" in text
    assert "Reset password" in html
