"""SMTP replies as real mail servers send them → the right verdict.

Getting these right is the difference between "invalid" and "unknown" for a
large share of business addresses.
"""

import pytest

from app.services.provider_policy import classify_smtp_reject_text, is_accept_all_provider
from app.services.smtp_check import classify_rcpt_response, major_provider_result, skip_probe_for


@pytest.mark.parametrize(
    "reply,expected",
    [
        # Google Workspace
        ("550-5.1.1 The email account that you tried to reach does not exist. Please try "
         "double-checking the recipient's email address for typos", "mailbox_unknown"),
        ("550-5.2.1 The email account that you tried to reach is disabled.", "mailbox_disabled"),
        ("552-5.2.2 The email account that you tried to reach is over quota.", "mailbox_full"),
        # Microsoft 365 (Directory-Based Edge Blocking + resolver)
        ("550 5.4.1 Recipient address rejected: Access denied. "
         "[AM0PR02MB1234.eurprd02.prod.outlook.com]", "mailbox_unknown"),
        ("550 5.1.10 RESOLVER.ADR.RecipientNotFound; Recipient not found by SMTP address lookup",
         "mailbox_unknown"),
        # Postfix / Exim / cPanel
        ("550 5.1.1 <a@b.com>: Recipient address rejected: User unknown in virtual mailbox table",
         "mailbox_unknown"),
        ("550 No Such User Here", "mailbox_unknown"),
        ("550 Unrouteable address", "mailbox_unknown"),
        ("552 Mailbox full", "mailbox_full"),
        # Policy / reputation — about us, not the mailbox
        ("554 5.7.1 Service unavailable; Client host [1.2.3.4] blocked using zen.spamhaus.org",
         "policy"),
        ("550 5.7.606 Access denied, banned sending IP [1.2.3.4]", "policy"),
        ("550 5.1.1 Rejected: your IP has a poor reputation", "policy"),
        ("554 Relay access denied", "policy"),
        # Genuinely ambiguous
        ("550 Requested action not taken: mailbox unavailable", "ambiguous"),
        ("550 recipient rejected", "ambiguous"),
        # An IP address is not an enhanced status code
        ("550 connection from 5.1.10.200 refused by policy", "policy"),
    ],
)
def test_real_world_replies(reply, expected):
    assert classify_smtp_reject_text(reply) == expected


def test_m365_unknown_user_is_confident_invalid():
    r = classify_rcpt_response(
        "acme-com.mail.protection.outlook.com",
        550,
        b"5.4.1 Recipient address rejected: Access denied. [SN1NAM02FT0123.eop-nam02.prod.protection.outlook.com]",
    )
    assert r.status == "rejected" and r.confident and r.kind == "mailbox_unknown"


def test_full_mailbox_is_flagged():
    r = classify_rcpt_response("mx.acme.com", 552, b"5.2.2 Mailbox full")
    assert r.status == "rejected" and r.kind == "mailbox_full"


def test_temporary_full_mailbox_is_retryable_not_invalid():
    r = classify_rcpt_response("mx.acme.com", 452, b"4.2.2 Mailbox full, try later")
    assert r.status == "unknown" and r.retryable


def test_policy_block_is_untestable_not_invalid():
    r = classify_rcpt_response("mx.acme.com", 554, b"5.7.1 Client host blocked using bl.spamcop.net")
    assert r.status == "unknown" and not r.confident and r.testable is False


def test_yahoo_hosted_isp_is_never_probed_even_when_opted_in(monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("SMTP_PROBE_MAJOR_PROVIDERS", "att.net,yahoo.com")
    get_settings.cache_clear()
    try:
        mx = [{"host": "mx-biz.mail.am0.yahoodns.net", "preference": 1}]
        assert skip_probe_for("att.net", mx)
        assert skip_probe_for("yahoo.com")
        # Unknown ISP on Yahoo's MX platform: detected from the MX host
        assert is_accept_all_provider("some-isp.example", mx)
        result = major_provider_result("some-isp.example", mx)
        assert result.status == "unknown" and result.testable is False
        assert "accepts every recipient" in (result.reason or "")
    finally:
        get_settings.cache_clear()


def test_validator_reports_mailbox_full_sub_status(monkeypatch):
    from app.services import validator
    from app.services.catchall_check import CatchAllResult
    from app.services.dns_check import DnsResult
    from app.services.smtp_check import SmtpResult

    monkeypatch.setattr(
        validator, "check_dns_mx",
        lambda d: DnsResult(domain_ok=True, mx_ok=True, hosts=[{"host": "mx.acme-corp.com", "preference": 10}]),
    )
    monkeypatch.setattr(
        validator, "probe_mailbox",
        lambda e, h: SmtpResult(status="rejected", reason="full", confident=True, kind="mailbox_full"),
    )
    monkeypatch.setattr(validator, "check_catch_all", lambda *a: CatchAllResult(value=False, reason="no"))
    r = validator.validate_email_address("jane@acme-corp.com", include_domain_age=False)
    assert r.status == "invalid" and r.sub_status == "mailbox_full"
