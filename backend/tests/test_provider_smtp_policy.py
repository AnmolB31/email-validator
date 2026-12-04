from app.services.provider_policy import (
    classify_smtp_reject_text,
    is_major_mailbox_provider,
)
from app.services.smtp_check import (
    SmtpResult,
    clear_smtp_cache,
    probe_mailbox,
)


def test_gmail_is_major_provider():
    assert is_major_mailbox_provider("gmail.com") is True
    assert is_major_mailbox_provider("outlook.com") is True
    assert is_major_mailbox_provider("acme-corp.example") is False


def test_gmail_probe_returns_unknown_not_rejected(monkeypatch):
    monkeypatch.setenv("SMTP_CHECK_ENABLED", "true")
    from app.config import get_settings

    get_settings.cache_clear()
    result = probe_mailbox(
        "someone@gmail.com",
        [{"host": "gmail-smtp-in.l.google.com", "preference": 5}],
    )
    assert result.status == "unknown"
    assert result.confident is False
    assert "major mailbox provider" in (result.reason or "").lower()
    get_settings.cache_clear()


def test_classify_mailbox_unknown_vs_policy():
    assert classify_smtp_reject_text("550 5.1.1 User unknown") == "mailbox_unknown"
    assert classify_smtp_reject_text("550 Client host blocked") == "policy"
    assert classify_smtp_reject_text("550 Denied") == "policy"
    assert (
        classify_smtp_reject_text("550 recipient rejected due to anti-spam policy")
        == "policy"
    )
    assert classify_smtp_reject_text("550 recipient rejected") == "ambiguous"


def test_transient_smtp_failures_are_retried(monkeypatch):
    from app.services import smtp_check

    monkeypatch.setenv("SMTP_CHECK_ENABLED", "true")
    from app.config import get_settings

    get_settings.cache_clear()
    clear_smtp_cache()
    attempts = 0

    def timeout_probe(host, email, timeout):
        nonlocal attempts
        attempts += 1
        return SmtpResult(status="timeout", reason="timed out")

    monkeypatch.setattr(smtp_check, "_probe_host", timeout_probe)
    hosts = [{"host": "mx.example.com", "preference": 10}]

    try:
        assert probe_mailbox("person@example.com", hosts).status == "timeout"
        assert probe_mailbox("person@example.com", hosts).status == "timeout"
        assert attempts == 2
    finally:
        clear_smtp_cache()
        get_settings.cache_clear()
