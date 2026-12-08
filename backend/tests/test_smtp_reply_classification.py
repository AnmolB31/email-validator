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


# ---- Real-world replies, by mail system, through the full RCPT reader --------
# "rejected" (invalid) only when the server says the mailbox does not exist, is
# disabled or is full. A refusal aimed at us (IP, reputation, rate, relay) or
# wording that could mean either is never "invalid": a wrong invalid costs a
# client a real customer.

CASES = [
    # (mail system, MX host, code, reply text, expected "status/kind")
    ("Google: no such account", "aspmx.l.google.com", 550,
     "5.1.1 The email account that you tried to reach does not exist. Please try double-checking the recipient's email address",
     "rejected/mailbox_unknown"),
    ("Google: disabled account", "aspmx.l.google.com", 550,
     "5.2.1 The email account that you tried to reach is disabled.", "rejected/mailbox_disabled"),
    ("Google: over quota (temporary)", "aspmx.l.google.com", 452,
     "4.2.2 The email account that you tried to reach is over quota", "unknown/greylisted"),
    ("Google: unsolicited mail", "aspmx.l.google.com", 550,
     "5.7.1 [203.0.113.9] Our system has detected that this message is likely unsolicited mail", "unknown/antispam"),
    ("Google: rate limit", "aspmx.l.google.com", 421,
     "4.7.0 [203.0.113.9] Our system has detected an unusual rate of unsolicited mail", "unknown/greylisted"),
    ("Microsoft 365: unknown recipient (edge blocking)", "corp-com.mail.protection.outlook.com", 550,
     "5.4.1 Recipient address rejected: Access denied. AS(201806281) [BN8NAM12FT012.eop-nam12.prod.protection.outlook.com]",
     "rejected/mailbox_unknown"),
    ("Microsoft 365: our IP on Spamhaus", "corp-com.mail.protection.outlook.com", 550,
     "5.7.1 Service unavailable, Client host [203.0.113.9] blocked using Spamhaus", "unknown/antispam"),
    ("Microsoft 365: banned sending IP", "corp-com.mail.protection.outlook.com", 550,
     "5.7.606 Access denied, banned sending IP [203.0.113.9]", "unknown/antispam"),
    ("Exchange on-premises: RecipientNotFound", "mail.corp-vm.com", 550,
     "5.1.10 RESOLVER.ADR.RecipientNotFound; Recipient not found by SMTP address lookup", "rejected/mailbox_unknown"),
    ("Exchange on-premises: user unknown", "mail.corp-vm.com", 550, "5.1.1 User unknown", "rejected/mailbox_unknown"),
    ("Outlook.com: generic 'mailbox unavailable'", "outlook-com.olc.protection.outlook.com", 550,
     "5.5.0 Requested action not taken: mailbox unavailable (S2017062302)", "unknown/None"),
    ("iCloud", "mx01.mail.icloud.com", 550, "5.1.1 <x@icloud.com>: user does not exist", "rejected/mailbox_unknown"),
    ("Zoho", "mx.zoho.com", 550, "5.1.1 User does not exist - <x@corp-vm.com>", "rejected/mailbox_unknown"),
    ("Mimecast: invalid recipient", "eu-smtp-inbound-1.mimecast.com", 550,
     "Invalid Recipient - https://community.mimecast.com/docs/DOC-1369#550", "rejected/mailbox_unknown"),
    ("Mimecast: envelope blocked", "eu-smtp-inbound-1.mimecast.com", 550,
     "Administrative prohibition - envelope blocked", "unknown/antispam"),
    ("Proofpoint", "mx0a-001.pphosted.com", 550, "5.1.1 User Unknown", "rejected/mailbox_unknown"),
    ("Barracuda", "d1.barracudanetworks.com", 550, "No such user (x@corp-vm.com)", "rejected/mailbox_unknown"),
    ("Postfix: virtual table", "mail.corp-vm.com", 550,
     "5.1.1 <x@corp-vm.com>: Recipient address rejected: User unknown in virtual mailbox table", "rejected/mailbox_unknown"),
    ("Postfix: soft_bounce", "mail.corp-vm.com", 450,
     "4.1.1 <x@corp-vm.com>: Recipient address rejected: User unknown in local recipient table", "unknown/greylisted"),
    ("Postfix: relay denied", "mail.corp-vm.com", 554, "5.7.1 <x@corp-vm.com>: Relay access denied", "unknown/antispam"),
    ("Postfix: no reverse DNS", "mail.corp-vm.com", 450,
     "4.7.1 Client host rejected: cannot find your reverse hostname", "unknown/greylisted"),
    ("Exim", "mail.corp-vm.com", 550, "Unrouteable address", "rejected/mailbox_unknown"),
    ("qmail: not a local domain", "mail.corp-vm.com", 553,
     "sorry, that domain isn't in my list of allowed rcpthosts (#5.7.1)", "unknown/antispam"),
    ("Yandex / Yandex 360 business domain", "mx.yandex.net", 550, "5.7.1 No such user!", "rejected/mailbox_unknown"),
    ("Same wording from another host stays a policy refusal", "mail.corp-vm.com", 550,
     "5.7.1 No such user!", "unknown/antispam"),
    ("Mail.ru", "mxs.mail.ru", 550,
     "Message was not accepted -- invalid mailbox.  Local mailbox x@mail.ru is unavailable: user not found",
     "rejected/mailbox_unknown"),
    ("GMX / Web.de: generic 'mailbox unavailable'", "mx00.emig.gmx.net", 550,
     "Requested action not taken: mailbox unavailable", "unknown/None"),
    ("Mailbox full", "mail.corp-vm.com", 552, "5.2.2 Mailbox full", "rejected/mailbox_full"),
    ("Mailbox over quota", "mail.corp-vm.com", 550,
     "5.2.2 <x@corp-vm.com>: Recipient address rejected: Mailbox is over quota", "rejected/mailbox_full"),
    ("User has moved", "mail.corp-vm.com", 551, "5.1.6 User has moved; please try <y@corp-vm.com>", "rejected/mailbox_unknown"),
    ("German", "mail.firma-vm.de", 550, "Benutzer unbekannt", "rejected/mailbox_unknown"),
    ("French", "mail.societe-vm.fr", 550, "Destinataire inconnu", "rejected/mailbox_unknown"),
    ("Spanish", "mail.empresa-vm.es", 550, "El usuario no existe", "rejected/mailbox_unknown"),
    ("Portuguese", "mail.empresa-vm.com.br", 550, "Usuário inexistente", "rejected/mailbox_unknown"),
    ("Italian", "mail.azienda-vm.it", 550, "Utente sconosciuto", "rejected/mailbox_unknown"),
    ("Dutch", "mail.bedrijf-vm.nl", 550, "Onbekende gebruiker", "rejected/mailbox_unknown"),
    ("Russian", "mail.kompania-vm.ru", 550, "Пользователь не найден", "rejected/mailbox_unknown"),
    ("German 'sender unknown' is about us, not the mailbox", "mail.firma-vm.de", 550,
     "Absender unbekannt", "unknown/None"),
    ("Accepted", "mail.corp-vm.com", 250, "2.1.5 Recipient OK", "accepted/None"),
]


@pytest.mark.parametrize(("system", "host", "code", "text", "expected"), CASES, ids=[c[0] for c in CASES])
def test_real_world_reply(system, host, code, text, expected):
    result = classify_rcpt_response(host, code, text)
    assert f"{result.status}/{result.kind}" == expected


def test_only_a_mailbox_answer_is_ever_invalid():
    """Nothing that is about our IP or reputation may mark an address invalid."""
    for _system, host, code, text, expected in CASES:
        result = classify_rcpt_response(host, code, text)
        if result.kind == "antispam":
            assert result.status == "unknown" and not result.testable
        if result.status == "rejected":
            assert expected.startswith("rejected/")
