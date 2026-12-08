"""Admin → Monitoring "Mailbox checks" readiness (network stubbed)."""

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.services import smtp_readiness as sr
from tests.test_credits import _register, app  # noqa: F401  (shared test database setup)


@pytest.fixture
def stub_network(monkeypatch):
    calls = []
    monkeypatch.setattr(sr, "_in_dns", lambda name, *rtypes: name.endswith("example.com"))
    monkeypatch.setattr(sr, "_live_check", lambda domain, timeout: (calls.append(domain) or True, "answered"))
    return calls


def test_ready_when_everything_passes(stub_network, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "smtp_check_enabled", True)
    monkeypatch.setattr(s, "smtp_helo_host", "verify.example.com")
    monkeypatch.setattr(s, "smtp_mail_from", "verify@example.com")
    result = sr.smtp_readiness()
    assert result["ready"] is True
    assert [c["id"] for c in result["checks"]] == ["enabled", "helo", "sender", "google", "microsoft"]
    assert stub_network == ["gmail.com", "outlook.com"]


def test_not_ready_names_each_problem(stub_network, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "smtp_check_enabled", False)
    monkeypatch.setattr(s, "smtp_helo_host", "verify.missing-vm.test")
    monkeypatch.setattr(s, "smtp_mail_from", "verify@missing-vm.test")
    result = sr.smtp_readiness()
    assert result["ready"] is False
    assert not any(c["ok"] for c in result["checks"])
    assert stub_network == []  # no live probe when checks are turned off
    assert "SMTP_MAIL_FROM" in next(c for c in result["checks"] if c["id"] == "sender")["detail"]


def test_endpoint_is_admin_only(stub_network):
    with TestClient(app) as client:
        admin = client.post(
            "/api/v1/auth/login", json={"email": "admin@example.com", "password": "Admin@12345"}
        ).json()["access_token"]
        res = client.get("/api/v1/admin/smtp-readiness", headers={"Authorization": f"Bearer {admin}"})
        assert res.status_code == 200, res.text
        assert {"ready", "checks"} <= set(res.json())
        user = _register(client, "readiness-user@example.com")
        assert client.get("/api/v1/admin/smtp-readiness", headers=user).status_code == 403
