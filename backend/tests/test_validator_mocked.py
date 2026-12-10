from unittest.mock import patch

from app.services.catchall_check import CatchAllResult
from app.services.dns_check import DnsResult
from app.services.smtp_check import SmtpResult
from app.services.validator import validate_email_address


def test_malformed_skips_network():
    with patch("app.services.validator.check_dns_mx") as dns_mock:
        result = validate_email_address("not-an-email")
        dns_mock.assert_not_called()
        assert result.status == "invalid"
        assert result.score == 0
        assert result.checks["syntax"]["status"] == "fail"
        assert result.checks["smtp"]["status"] == "skipped"


def test_role_address_not_syntax_invalid():
    dns = DnsResult(domain_ok=True, mx_ok=True, hosts=[{"host": "mx.example.com", "preference": 10}])
    smtp = SmtpResult(status="skipped", reason="disabled")

    with (
        patch("app.services.validator.check_dns_mx", return_value=dns),
        patch("app.services.validator.probe_mailbox", return_value=smtp),
        patch(
            "app.services.validator.check_catch_all",
            return_value=type("C", (), {"value": None, "reason": "skipped"})(),
        ),
    ):
        result = validate_email_address("support@example.com")

    assert result.syntax_valid is True
    assert result.role_based is True
    assert result.status == "risky"
    assert result.smtp_status == "skipped"
    assert any("role" in r.lower() for r in result.score_reasons)


def test_smtp_blocked_is_unknown_and_not_safe_to_send_in_strict_mode(monkeypatch):
    monkeypatch.setattr("app.services.scoring._strict_default", lambda: True)
    dns = DnsResult(domain_ok=True, mx_ok=True, hosts=[{"host": "mx.example.com", "preference": 10}])
    smtp = SmtpResult(status="blocked", reason="port 25 blocked", testable=False)

    with (
        patch("app.services.validator.check_dns_mx", return_value=dns),
        patch("app.services.validator.probe_mailbox", return_value=smtp),
        patch(
            "app.services.validator.check_catch_all",
            return_value=type("C", (), {"value": None, "reason": "skipped"})(),
        ),
    ):
        result = validate_email_address("john@example.com")

    assert result.status == "unknown"
    assert result.smtp_status == "blocked"
    assert result.smtp_confident is False
    assert result.send_recommendation == "caution"
    assert result.checks["smtp"]["confident"] is False
    assert next(g for g in result.verification_gates if g["id"] == "mailbox")["state"] == "unknown"


def test_timeout_gate_is_unknown_not_passed(monkeypatch):
    monkeypatch.setattr("app.services.scoring._strict_default", lambda: True)
    dns = DnsResult(domain_ok=True, mx_ok=True, hosts=[{"host": "mx.example.com", "preference": 10}])
    smtp = SmtpResult(status="timeout", reason="SMTP connection timed out", testable=False)

    with (
        patch("app.services.validator.check_dns_mx", return_value=dns),
        patch("app.services.validator.probe_mailbox", return_value=smtp),
        patch(
            "app.services.validator.check_catch_all",
            return_value=type("C", (), {"value": None, "reason": "SMTP timeout"})(),
        ),
    ):
        result = validate_email_address("john@example.com")

    mailbox_gate = next(g for g in result.verification_gates if g["id"] == "mailbox")
    assert result.status == "unknown"
    assert mailbox_gate["state"] == "unknown"
    assert mailbox_gate["passed"] is False


def test_prechecked_catch_all_skips_per_address_smtp_and_is_risky():
    dns = DnsResult(domain_ok=True, mx_ok=True, hosts=[{"host": "mx.example.com", "preference": 10}])
    catch_all = CatchAllResult(value=True, reason="Domain accepted a random address")

    with (
        patch("app.services.validator.check_dns_mx", return_value=dns) as dns_mock,
        patch("app.services.validator.probe_mailbox") as smtp_mock,
    ):
        result = validate_email_address(
            "jane@example.com",
            dns_result=dns,
            prechecked_catch_all=catch_all,
        )

    dns_mock.assert_not_called()
    smtp_mock.assert_not_called()
    assert result.status == "risky"
    assert result.smtp_status == "skipped"  # every address is accepted there: not probed
    assert result.catch_all is True
    assert result.send_recommendation == "caution"


def test_gmail_is_valid_medium_confidence_by_default(monkeypatch):
    monkeypatch.setattr("app.services.scoring._strict_default", lambda: False)
    dns = DnsResult(domain_ok=True, mx_ok=True, hosts=[{"host": "gmail-smtp-in.l.google.com", "preference": 5}])
    with patch("app.services.validator.check_dns_mx", return_value=dns):
        result = validate_email_address("priya.sharma@gmail.com", include_domain_age=False)
    assert result.status == "valid"
    assert result.confidence == "medium"
    assert result.send_recommendation == "safe_to_send"
    assert result.sub_status == "mailbox_not_probed"


def test_typo_domain_is_risky_with_suggestion(monkeypatch):
    monkeypatch.setattr("app.services.scoring._strict_default", lambda: False)
    dns = DnsResult(domain_ok=True, mx_ok=True, hosts=[{"host": "mx.gmal.com", "preference": 5}])
    smtp = SmtpResult(status="blocked", reason="port 25 blocked", testable=False)
    with (
        patch("app.services.validator.check_dns_mx", return_value=dns),
        patch("app.services.validator.probe_mailbox", return_value=smtp),
    ):
        result = validate_email_address("smehta@gmal.com", include_domain_age=False)
    assert result.status == "risky"
    assert result.did_you_mean == "smehta@gmail.com"
    assert result.sub_status == "possible_typo"


def _verify_with_reply(
    email: str, code: int, text: str, mx: str = "tenant-com.mail.protection.outlook.com", catch_all: bool | None = False
):
    """Run the validator as if the domain's mail server gave this RCPT reply."""
    from app.services.smtp_check import classify_rcpt_response

    dns = DnsResult(domain_ok=True, mx_ok=True, hosts=[{"host": mx, "preference": 0}])
    with (
        patch("app.services.validator.check_dns_mx", return_value=dns),
        patch("app.services.validator.probe_mailbox", return_value=classify_rcpt_response(mx, code, text)),
        patch("app.services.validator.check_catch_all", return_value=CatchAllResult(value=catch_all, reason="stub")),
    ):
        return validate_email_address(email, include_domain_age=False)


def test_server_refusing_our_ip_is_unknown_not_valid():
    """The real case: Microsoft 365 refused the check because our IP is on Spamhaus."""
    result = _verify_with_reply(
        "former.employee@company-vm.com",
        550,
        "5.7.1 Service unavailable, Client host [203.0.113.9] blocked using Spamhaus",
    )
    assert result.status == "unknown"  # refunded, never "valid 90"
    assert result.sub_status == "antispam_system"
    assert "refused the check" in result.reason


def test_microsoft_365_unknown_recipient_is_invalid():
    result = _verify_with_reply(
        "former.employee@company-vm.com",
        550,
        "5.4.1 Recipient address rejected: Access denied. AS(201806281)",
    )
    assert result.status == "invalid"
    assert result.sub_status == "mailbox_not_found"


def test_greylisted_address_is_unknown_with_greylisted_sub_status():
    result = _verify_with_reply("someone@company-vm.com", 450, "4.2.0 greylisted, try again later", mx="mx.company-vm.com")
    assert result.status == "unknown"
    assert result.sub_status == "greylisted"


def test_accepted_mailbox_with_inconclusive_catch_all_is_not_labelled_unprobed():
    """The mailbox was probed and accepted; only the catch-all test was inconclusive."""
    result = _verify_with_reply("someone@company-vm.com", 250, "2.1.5 OK", mx="mx.company-vm.com", catch_all=None)
    assert result.status == "valid"
    assert result.sub_status == "mailbox_acceptance_unconfirmed"


def test_yandex_no_such_user_is_invalid():
    result = _verify_with_reply("gone@company-vm.ru", 550, "5.7.1 No such user!", mx="mx.yandex.net")
    assert result.status == "invalid"
    assert result.sub_status == "mailbox_not_found"


def test_slow_dns_lookup_is_retried_once():
    slow = DnsResult(domain_ok=False, mx_ok=False, domain_reason="DNS lookup timed out", mx_reason="MX lookup timed out")
    gone = DnsResult(domain_ok=False, mx_ok=False, domain_reason="Domain does not exist (NXDOMAIN)", mx_reason="No MX")
    with patch("app.services.validator.check_dns_mx", side_effect=[slow, gone]) as dns_mock:
        assert validate_email_address("a@retry-me.example", include_domain_age=False).status == "invalid"
    assert dns_mock.call_count == 2
    with patch("app.services.validator.check_dns_mx", side_effect=[slow, slow]) as dns_mock:
        assert validate_email_address("a@retry-me.example", include_domain_age=False).status == "unknown"
    assert dns_mock.call_count == 2
