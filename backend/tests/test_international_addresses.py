"""International addresses: domains in other scripts (münchen.de, 例子.广告) and
mailbox names with non-ASCII letters (josé@...). Mail servers expect the domain in
its ASCII (punycode) form, and a non-ASCII mailbox name needs SMTPUTF8 (RFC 6531)."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from app.config import get_settings
from app.services import bulk_engine as be
from app.services import catchall_check, smtp_check
from app.services.dns_check import DnsResult
from app.services.smtp_check import probe_domain_session, probe_mailbox
from app.services.syntax_check import check_syntax
from app.services.validator import validate_email_address

from .fake_smtp import FakeSmtpServer, free_port

HOSTS = [{"host": "127.0.0.1", "preference": 0}]
PUNY = "xn--mnchen-3ya.de"  # münchen.de


@pytest.fixture
def smtp_port(monkeypatch):
    port = free_port()
    monkeypatch.setenv("SMTP_CHECK_ENABLED", "true")
    monkeypatch.setenv("SMTP_PORT", str(port))
    monkeypatch.setenv("SMTP_TIMEOUT_SECONDS", "2")
    monkeypatch.setenv("VALID_REQUIRES_SMTP_CONFIRMATION", "false")
    get_settings.cache_clear()
    smtp_check.clear_smtp_cache()
    catchall_check.clear_catch_all_cache()
    yield port
    smtp_check.clear_smtp_cache()
    catchall_check.clear_catch_all_cache()
    get_settings.cache_clear()


@pytest.mark.parametrize(
    "email", ["test@münchen.de", f"info@{PUNY}", "josé@example.es", "用户@例子.广告", "δοκιμή@παράδειγμα.δοκιμή"]
)
def test_international_addresses_pass_syntax(email):
    assert check_syntax(email).passed


def test_international_domain_is_probed_in_ascii_form(smtp_port):
    with FakeSmtpServer("127.0.0.1", smtp_port, domains={PUNY: {"mailboxes": {"test"}}}):
        assert probe_mailbox("test@münchen.de", HOSTS).status == "accepted"
        missing = probe_mailbox("nobody@münchen.de", HOSTS)
        assert (missing.status, missing.kind) == ("rejected", "mailbox_unknown")


def test_non_ascii_mailbox_name_uses_smtputf8_when_offered(smtp_port):
    with FakeSmtpServer("127.0.0.1", smtp_port, domains={"example.es": {"mailboxes": {"josé"}}}, smtputf8=True):
        assert probe_mailbox("josé@example.es", HOSTS).status == "accepted"
        assert probe_mailbox("maría@example.es", HOSTS).status == "rejected"


def test_non_ascii_mailbox_name_without_smtputf8_is_unknown_not_a_crash(smtp_port):
    with FakeSmtpServer("127.0.0.1", smtp_port, domains={"example.es": {"mailboxes": {"josé"}}}):
        result = probe_mailbox("josé@example.es", HOSTS)
    assert result.status == "unknown"
    assert "SMTPUTF8" in result.reason


def test_bulk_session_handles_international_addresses(smtp_port):
    with FakeSmtpServer("127.0.0.1", smtp_port, domains={PUNY: {"mailboxes": {"test"}}}):
        out = probe_domain_session(
            "münchen.de", HOSTS, ["test@münchen.de", "nobody@münchen.de", "jürgen@münchen.de"]
        )
    assert out.catch_all is False  # the catch-all probe went out in ASCII form too
    assert out.results["test@münchen.de"].status == "accepted"
    assert out.results["nobody@münchen.de"].status == "rejected"
    assert out.results["jürgen@münchen.de"].status == "unknown"  # server has no SMTPUTF8


def test_full_verification_of_international_domain(smtp_port):
    dns = DnsResult(domain_ok=True, mx_ok=True, hosts=HOSTS)
    with (
        FakeSmtpServer("127.0.0.1", smtp_port, domains={PUNY: {"mailboxes": {"test"}}}),
        patch("app.services.validator.check_dns_mx", return_value=dns),
    ):
        good = validate_email_address("test@münchen.de", include_domain_age=False)
        bad = validate_email_address("nobody@münchen.de", include_domain_age=False)
    assert (good.status, good.sub_status) == ("valid", "mailbox_accepted")
    assert (bad.status, bad.sub_status) == ("invalid", "mailbox_not_found")


def test_bulk_job_with_international_addresses(smtp_port, monkeypatch):
    dns = DnsResult(domain_ok=True, mx_ok=True, hosts=HOSTS)
    monkeypatch.setattr(be, "check_dns_mx", lambda _domain: dns)
    emails = ["test@münchen.de", "nobody@münchen.de", f"test@{PUNY}"]
    with FakeSmtpServer("127.0.0.1", smtp_port, domains={PUNY: {"mailboxes": {"test"}}}):
        out = {}
        for batch in be.BulkEngine().run(emails):
            for idx, result in batch:
                out[emails[idx]] = result
    assert out["test@münchen.de"].status == "valid"
    assert out["nobody@münchen.de"].status == "invalid"
    assert out[f"test@{PUNY}"].status == "valid"  # same mailbox written in punycode
