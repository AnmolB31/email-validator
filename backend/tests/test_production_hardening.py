from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from app.config import Settings, validate_production_settings
from app.middleware import RateLimitMiddleware


def test_production_refuses_default_secrets():
    s = Settings(app_env="production", database_url="postgresql+psycopg://u:p@h/db")
    problems = validate_production_settings(s)
    assert any("JWT_SECRET" in p for p in problems)
    assert any("DATA_ENCRYPTION_KEY" in p for p in problems)
    assert any("SEED_ADMIN_PASSWORD" in p for p in problems)


def test_production_ok_with_strong_settings():
    strong = "x" * 40
    s = Settings(
        app_env="production",
        database_url="postgresql+psycopg://u:p@h/db",
        jwt_secret=strong,
        data_encryption_key=strong + "y",
        engagement_webhook_secret=strong + "z",
        seed_admin_password="S0me-Long-Admin-Passw0rd!",
        mail_smtp_host="smtp.example.com",
    )
    assert validate_production_settings(s) == []


def test_production_without_mail_only_warns():
    strong = "x" * 40
    s = Settings(
        app_env="production",
        database_url="postgresql+psycopg://u:p@h/db",
        jwt_secret=strong,
        data_encryption_key=strong + "y",
        engagement_webhook_secret=strong + "z",
        seed_admin_password="S0me-Long-Admin-Passw0rd!",
        mail_smtp_host="",
    )
    problems = validate_production_settings(s)
    assert len(problems) == 1 and problems[0].startswith("WARNING") and "MAIL_SMTP_HOST" in problems[0]


def test_development_has_no_checks():
    assert validate_production_settings(Settings(app_env="development")) == []


def _app(trust: bool):
    app = Starlette(routes=[Route("/x", lambda r: PlainTextResponse("ok"))])
    app.add_middleware(RateLimitMiddleware, limit=3, window=60, trust_proxy=trust)
    return app


def test_rate_limit_cannot_be_bypassed_with_fake_forwarded_for(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "3")
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        client = TestClient(_app(trust=False))
        codes = [
            client.get("/x", headers={"X-Forwarded-For": f"10.0.0.{i}"}).status_code
            for i in range(5)
        ]
        assert codes.count(429) == 2
    finally:
        get_settings.cache_clear()


def test_rate_limit_uses_proxy_ip_when_trusted(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "3")
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        client = TestClient(_app(trust=True))
        codes = [client.get("/x", headers={"X-Real-IP": f"10.0.0.{i}"}).status_code for i in range(5)]
        assert 429 not in codes
    finally:
        get_settings.cache_clear()


def test_brevo_api_transport(monkeypatch):
    from app.config import get_settings
    from app.services import mailer

    s = get_settings()
    monkeypatch.setattr(s, "brevo_api_key", "xkeysib-test")
    monkeypatch.setattr(s, "mail_smtp_host", "")
    monkeypatch.setattr(s, "mail_from", "Vali-Mail <sender@example.com>")
    assert s.mail_enabled
    calls = []

    class Res:
        def __init__(self, code):
            self.status_code, self.text = code, "{}"

    monkeypatch.setattr(mailer.httpx, "post", lambda url, **kw: calls.append((url, kw)) or Res(201))
    assert mailer.send_email_now("to@example.com", "Hi", "text", "<p>html</p>") is True
    url, kw = calls[0]
    assert url == mailer.BREVO_URL and kw["headers"]["api-key"] == "xkeysib-test"
    assert kw["json"]["sender"] == {"email": "sender@example.com", "name": "Vali-Mail"}
    assert kw["json"]["to"] == [{"email": "to@example.com"}]
    monkeypatch.setattr(mailer.httpx, "post", lambda url, **kw: Res(401))
    assert mailer.send_email_now("to@example.com", "Hi", "text") is False


def test_production_warns_when_only_one_captcha_key_is_set():
    strong = "x" * 40
    s = Settings(
        app_env="production",
        database_url="postgresql+psycopg://u:p@h/db",
        jwt_secret=strong,
        data_encryption_key=strong + "y",
        engagement_webhook_secret=strong + "z",
        seed_admin_password="S0me-Long-Admin-Passw0rd!",
        mail_smtp_host="smtp.example.com",
        turnstile_site_key="site-only",
    )
    problems = validate_production_settings(s)
    assert len(problems) == 1 and "TURNSTILE_SECRET_KEY" in problems[0] and problems[0].startswith("WARNING")
