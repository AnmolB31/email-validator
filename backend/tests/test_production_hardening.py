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
