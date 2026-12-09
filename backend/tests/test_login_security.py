"""Login standards: Argon2id, password policy, throttling + CAPTCHA, session cookie, two-step sign-in."""

import time
import uuid

import bcrypt
import pytest
from fastapi.testclient import TestClient

import app.database as database
from app.config import get_settings
from app.models import LoginThrottle, User
from app.services import captcha, mfa
from app.services.account_validation import validate_password
from app.services.auth_cookie import COOKIE_NAME
from tests.test_credits import app  # noqa: F401  (shared test database setup)

PASSWORD = "blue panther 42"
CSRF = {"X-Requested-With": "test"}


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _new_user(client: TestClient) -> tuple[str, dict]:
    name = f"ls{uuid.uuid4().hex[:10]}"
    email = f"{name}@example.com"
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "username": name, "password": PASSWORD, "full_name": "Login Tester", "captcha_token": "good"},
    )
    assert res.status_code == 201, res.text
    client.cookies.clear()
    return email, {"Authorization": f"Bearer {res.json()['access_token']}"}


def _login(client: TestClient, email: str, password: str = PASSWORD, **extra):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password, **extra})


def _user(email: str) -> User:
    db = database.SessionLocal()
    try:
        return db.query(User).filter(User.email == email).one()
    finally:
        db.close()


def _set_hash(email: str, password_hash: str) -> None:
    db = database.SessionLocal()
    try:
        db.query(User).filter(User.email == email).update({User.password_hash: password_hash})
        db.commit()
    finally:
        db.close()


# --- Password policy and storage --------------------------------------------


def test_password_policy_is_length_based_not_composition_based():
    for ok in ("correct horse battery", "bluepanther42", "Xk9#mQ2v", "ñandú-pájaro-azul", "x" * 7 + "yz"):
        assert validate_password(ok) == ok
    assert validate_password("a" * 64 + "Bc") and validate_password("q" * 120 + "wertyu")
    for bad in ("short7!", "password123", "Sunshine2024!", "12345678", "abcdefgh", "aaaaaaaa", "x" * 129):
        with pytest.raises(ValueError):
            validate_password(bad)


def test_new_passwords_use_argon2id_and_old_bcrypt_hashes_upgrade_on_login(client):
    email, _ = _new_user(client)
    assert _user(email).password_hash.startswith("$argon2id$")

    _set_hash(email, bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt(rounds=4)).decode())
    assert _login(client, email).status_code == 200
    assert _user(email).password_hash.startswith("$argon2id$")
    assert _login(client, email).status_code == 200


def test_wrong_password_and_unknown_email_get_the_same_answer(client):
    email, _ = _new_user(client)
    wrong = _login(client, email, "not the password")
    unknown = _login(client, f"nobody{uuid.uuid4().hex[:8]}@example.com", "not the password")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "Invalid email or password", "captcha_required": False}


# --- Throttling ---------------------------------------------------------------


def test_sign_in_pauses_after_repeated_failures_even_for_the_right_password(client):
    s = get_settings()
    email, _ = _new_user(client)
    for _ in range(s.login_lock_after - 1):
        assert _login(client, email, "wrong guess").status_code == 401
    locked = _login(client, email, "wrong guess")
    assert locked.status_code == 429 and "paused" in locked.json()["detail"]
    assert int(locked.headers["Retry-After"]) > 0
    # The right password doesn't get through during the pause
    assert _login(client, email).status_code == 429


def test_unknown_emails_are_paused_too_so_the_pause_reveals_nothing(client):
    ghost = f"ghost{uuid.uuid4().hex[:8]}@example.com"
    for _ in range(get_settings().login_lock_after - 1):
        assert _login(client, ghost, "guess").status_code == 401
    assert _login(client, ghost, "guess").status_code == 429


def test_password_reset_ends_the_pause(client):
    from app.services import password_reset

    email, _ = _new_user(client)
    for _ in range(get_settings().login_lock_after):
        _login(client, email, "wrong guess")
    assert _login(client, email).status_code == 429

    db = database.SessionLocal()
    try:
        token = password_reset.request_password_reset(db, email)
    finally:
        db.close()
    assert token
    res = client.post("/api/v1/auth/reset-password", json={"token": token, "password": "new blue panther 7"})
    assert res.status_code == 200
    assert _login(client, email, "new blue panther 7").status_code == 200


@pytest.fixture
def captcha_on(monkeypatch):
    monkeypatch.setenv("TURNSTILE_SITE_KEY", "site-key")
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "secret-key")
    get_settings.cache_clear()

    class _Reply:
        def __init__(self, ok: bool):
            self.ok = ok

        def raise_for_status(self) -> None:
            pass

        def json(self) -> dict:
            return {"success": self.ok, "error-codes": []}

    monkeypatch.setattr(captcha.httpx, "post", lambda url, data, timeout: _Reply(data["response"] == "good"))
    yield
    get_settings.cache_clear()


def test_captcha_is_asked_only_after_repeated_failures(client, captcha_on):
    email, _ = _new_user(client)
    # Earlier tests failed many sign-ins from this same test client address
    db = database.SessionLocal()
    db.query(LoginThrottle).delete()
    db.commit()
    db.close()
    # First failures: no CAPTCHA, normal users never see it
    for i in range(get_settings().login_captcha_after - 1):
        assert _login(client, email, "wrong").json()["captcha_required"] is False
    assert _login(client, email, "wrong").json()["captcha_required"] is True
    # Now the right password alone isn't enough...
    res = _login(client, email)
    assert res.status_code == 400 and res.json()["captcha_required"] is True
    assert _login(client, email, captcha_token="bad").status_code == 400
    # ...but with a passed check it signs in, and the counter resets
    assert _login(client, email, captcha_token="good").status_code == 200
    assert _login(client, email).status_code == 200


# --- Session cookie -------------------------------------------------------------


def test_sign_in_sets_an_httponly_samesite_cookie_that_logout_clears(client):
    email, _ = _new_user(client)
    res = _login(client, email)
    cookie = res.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE_NAME}=")
    lowered = cookie.lower()
    assert "httponly" in lowered and "samesite=lax" in lowered and "path=/api" in lowered

    # The cookie alone signs requests in…
    assert client.get("/api/v1/auth/me").json()["email"] == email
    # …but a write needs the header a cross-site form can't send (CSRF)
    assert client.post("/api/v1/auth/logout").status_code == 403
    assert client.post("/api/v1/auth/logout", headers=CSRF).status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401


def test_cookie_is_secure_in_production(client, monkeypatch):
    email, _ = _new_user(client)
    monkeypatch.setattr(get_settings(), "app_env", "production")
    res = _login(client, email)
    assert "secure" in res.headers["set-cookie"].lower()
    assert res.headers["strict-transport-security"].startswith("max-age=")


# --- Two-step sign-in --------------------------------------------------------------


def _code(secret: str, offset_steps: int = 0) -> str:
    return mfa._totp(secret, int(time.time() // mfa.STEP_SECONDS) + offset_steps)


def _enable_mfa(client: TestClient, headers: dict) -> tuple[str, list[str]]:
    setup = client.post("/api/v1/auth/mfa/setup", headers=headers)
    assert setup.status_code == 200
    body = setup.json()
    assert body["otpauth_uri"].startswith("otpauth://totp/") and body["qr_svg"].startswith("data:image/svg+xml")
    assert client.post("/api/v1/auth/mfa/enable", headers=headers, json={"code": "000000"}).status_code == 400
    enabled = client.post("/api/v1/auth/mfa/enable", headers=headers, json={"code": _code(body["secret"], -1)})
    assert enabled.status_code == 200
    codes = enabled.json()["recovery_codes"]
    assert len(codes) == mfa.RECOVERY_CODE_COUNT
    return body["secret"], codes


def test_totp_matches_the_rfc_6238_test_vector():
    # RFC 6238 appendix B, SHA-1, T = 59 s; 8 digits there, the last 6 here
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # base32 of "12345678901234567890"
    assert mfa._totp(secret, 59 // 30) == "287082"


def test_two_step_sign_in_flow(client):
    email, headers = _new_user(client)
    secret, recovery = _enable_mfa(client, headers)
    assert client.get("/api/v1/auth/me", headers=headers).json()["mfa_enabled"] is True

    first = _login(client, email)
    assert first.status_code == 200
    body = first.json()
    assert body == {"mfa_required": True, "mfa_token": body["mfa_token"]}
    assert "set-cookie" not in first.headers  # no session until the code
    # The challenge isn't a session token
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {body['mfa_token']}"}).status_code == 401

    code = _code(secret)
    done = client.post("/api/v1/auth/mfa/verify", json={"mfa_token": body["mfa_token"], "code": code})
    assert done.status_code == 200 and done.json()["access_token"]
    # The same code can't be replayed
    again = _login(client, email).json()["mfa_token"]
    assert client.post("/api/v1/auth/mfa/verify", json={"mfa_token": again, "code": code}).status_code == 401

    # A recovery code works exactly once (dash and case don't matter)
    assert client.post("/api/v1/auth/mfa/verify", json={"mfa_token": again, "code": recovery[0].upper()}).status_code == 200
    again = _login(client, email).json()["mfa_token"]
    assert client.post("/api/v1/auth/mfa/verify", json={"mfa_token": again, "code": recovery[0]}).status_code == 401
    assert client.get("/api/v1/auth/me", headers=headers).json()["mfa_recovery_codes_left"] == mfa.RECOVERY_CODE_COUNT - 1


def test_wrong_codes_pause_the_challenge(client):
    email, headers = _new_user(client)
    secret, _ = _enable_mfa(client, headers)
    token = _login(client, email).json()["mfa_token"]
    for _ in range(5):
        assert client.post("/api/v1/auth/mfa/verify", json={"mfa_token": token, "code": "123456"}).status_code == 401
    paused = client.post("/api/v1/auth/mfa/verify", json={"mfa_token": token, "code": _code(secret, 1)})
    assert paused.status_code == 429


def test_turning_off_two_step_needs_a_code(client):
    email, headers = _new_user(client)
    secret, _ = _enable_mfa(client, headers)
    assert client.post("/api/v1/auth/mfa/disable", headers=headers, json={"code": "123456"}).status_code == 400
    res = client.post("/api/v1/auth/mfa/disable", headers=headers, json={"code": _code(secret, 1)})
    assert res.status_code == 200 and res.json()["mfa_enabled"] is False
    assert "access_token" in _login(client, email).json()


def test_admin_can_reset_a_users_two_step_sign_in(client):
    email, headers = _new_user(client)
    _enable_mfa(client, headers)
    admin = _login(client, "admin@example.com", "Admin@12345").json()
    admin_h = {"Authorization": f"Bearer {admin['access_token']}"}
    user_id = client.get("/api/v1/auth/me", headers=headers).json()["id"]

    assert client.post(f"/api/v1/admin/users/{user_id}/mfa/reset", headers=headers).status_code == 403
    res = client.post(f"/api/v1/admin/users/{user_id}/mfa/reset", headers=admin_h)
    assert res.status_code == 200 and res.json()["mfa_enabled"] is False
    # Signed out everywhere; the password alone signs in again
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert "access_token" in _login(client, email).json()


def test_google_sign_in_also_asks_for_the_code(client, monkeypatch):
    from app.api import auth as auth_api
    from app.services.google_auth import GoogleIdentity

    email, headers = _new_user(client)
    _enable_mfa(client, headers)
    monkeypatch.setattr(
        auth_api,
        "verify_google_id_token",
        lambda credential: GoogleIdentity(sub=f"g-{email}", email=email, name="Login Tester"),
    )
    res = client.post("/api/v1/auth/google", json={"credential": "x" * 40})
    assert res.status_code == 200 and res.json()["mfa_required"] is True


def test_auth_endpoints_have_their_own_tighter_rate_limit(monkeypatch):
    from starlette.applications import Starlette
    from starlette.responses import PlainTextResponse
    from starlette.routing import Route

    from app.middleware import RateLimitMiddleware

    async def ok(request):
        return PlainTextResponse("ok")

    small = Starlette(routes=[Route("/api/v1/auth/login", ok, methods=["POST"]), Route("/x", ok)])
    small.add_middleware(RateLimitMiddleware, limit=1000, window=60)
    monkeypatch.setenv("AUTH_RATE_LIMIT_PER_MINUTE", "2")
    get_settings.cache_clear()
    try:
        c = TestClient(small)
        assert [c.post("/api/v1/auth/login").status_code for _ in range(3)] == [200, 200, 429]
        assert c.get("/x").status_code == 200  # the rest of the API isn't affected
    finally:
        get_settings.cache_clear()
