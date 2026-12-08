"""Cloudflare Turnstile CAPTCHA on sign-up and "forgot password"."""

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.services import captcha
from tests.test_credits import app  # noqa: F401  (shared test database setup)


class _Reply:
    def __init__(self, body: dict):
        self.body = body

    def raise_for_status(self) -> None:
        pass

    def json(self) -> dict:
        return self.body


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("TURNSTILE_SITE_KEY", "site-key")
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "secret-key")
    get_settings.cache_clear()
    sent: list[dict] = []

    def fake_post(url, data, timeout):
        sent.append(data)
        if data["response"] == "down":
            raise httpx.ConnectError("no route")
        return _Reply({"success": data["response"] == "good", "error-codes": []})

    monkeypatch.setattr(captcha.httpx, "post", fake_post)
    with TestClient(app) as c:
        c.sent = sent
        yield c
    get_settings.cache_clear()


def _signup(client, email: str, token: str | None):
    body = {"email": email, "username": email.split("@")[0], "password": "Str0ng!Pass9", "full_name": "Tester"}
    if token is not None:
        body["captcha_token"] = token
    return client.post("/api/v1/auth/register", json=body)


def test_site_key_is_public_only_when_both_keys_are_set(client, monkeypatch):
    assert client.get("/api/v1/auth/config").json()["turnstile_site_key"] == "site-key"
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "")
    get_settings.cache_clear()
    assert client.get("/api/v1/auth/config").json()["turnstile_site_key"] is None


def test_signup_needs_a_passed_check(client):
    assert _signup(client, "capbot1@example.com", None).status_code == 400
    assert _signup(client, "capbot2@example.com", "bad").status_code == 400
    res = _signup(client, "caphuman@example.com", "good")
    assert res.status_code == 201, res.text
    assert client.sent[-1]["secret"] == "secret-key" and client.sent[-1]["response"] == "good"


def test_cloudflare_down_blocks_signup_without_creating_the_account(client):
    assert _signup(client, "capdown@example.com", "down").status_code == 503
    assert _signup(client, "capdown@example.com", "good").status_code == 201  # email was not taken


def test_forgot_password_needs_a_passed_check(client):
    url = "/api/v1/auth/forgot-password"
    assert client.post(url, json={"email": "someone@example.com"}).status_code == 400
    assert client.post(url, json={"email": "someone@example.com", "captcha_token": "bad"}).status_code == 400
    assert client.post(url, json={"email": "someone@example.com", "captcha_token": "good"}).status_code == 200


def test_login_is_not_affected(client):
    res = client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "Admin@12345"})
    assert res.status_code == 200
