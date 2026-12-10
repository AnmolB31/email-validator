"""Accuracy: typos, role mailboxes, long sessions, greylisting, catch-all and control mailboxes."""

from __future__ import annotations

import pytest

from app.config import get_settings
from app.services import bulk_engine as be
from app.services import catchall_check, smtp_check
from app.services.enrichment import build_enrichment
from app.services.role_check import check_role_based

from .fake_smtp import FakeSmtpServer
from .test_bulk_engine import _dns_map, _run, smtp_env  # noqa: F401 - fixture

OUTLOOK_REJECT = "550 5.5.0 Requested action not taken: mailbox unavailable"


def _typo_of(domain: str) -> str | None:
    """The suggestion for a domain whose mail works."""
    found = build_enrichment(
        local_part="jane.doe", domain=domain, mx_hosts=[{"host": f"mx.{domain}"}], syntax_ok=True,
        domain_ok=True, mx_ok=True, disposable=False, role_based=False, smtp_status="accepted",
        smtp_confident=True, catch_all=False, dns_ambiguous=False, include_domain_age=False,
    )["did_you_mean"]
    return found.split("@")[1] if found else None


@pytest.mark.parametrize(
    "domain",
    ["ge.com", "ey.com", "gm.com", "bac.com", "aon.com", "mi.com", "cloud.com", "pcloud.com", "email.com", "yahoo.co.id", "comcast.com", "gmail.com",
     "goal.com", "tmall.com", "kahoot.com", "mycloud.com", "mail.co", "comcast.net"],
)
def test_real_companies_are_not_typos(domain):
    assert _typo_of(domain) is None


@pytest.mark.parametrize(
    ("domain", "meant"),
    [("gmil.com", "gmail.com"), ("gmial.com", "gmail.com"), ("hotmil.com", "hotmail.com"),
     ("outlok.com", "outlook.com"), ("yaho.com", "yahoo.com"), ("icoud.com", "icloud.com"), ("gmali.com", "gmail.com"),
     ("homtail.com", "hotmail.com"), ("outlool.com", "outlook.com"), ("iclojd.com", "icloud.com"),
     ("rediffmial.com", "rediffmail.com"), ("comacst.net", "comcast.net"),
     ("gmailll.com", "gmail.com"), ("00hotmail.com", "hotmail.com"), ("gmai.cm", "gmail.com"),
     ("outlook.co", "outlook.com")],
)
def test_real_typos_are_caught(domain, meant):
    assert _typo_of(domain) == meant


def test_role_names_cover_business_inboxes_but_not_people():
    for role in ("finance", "legal", "recruitment", "invoices"):
        assert check_role_based(role).is_role_based, role
    for person in ("grant", "mark", "chase", "dean", "dev", "max"):
        assert not check_role_based(person).is_role_based, person


def test_role_mailbox_is_checked(smtp_env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(be, "check_dns_mx", _dns_map({"corp-vm.com": "127.0.0.1"}))
    with FakeSmtpServer("127.0.0.1", smtp_env, domains={"corp-vm.com": {"mailboxes": {"info"}}}):
        results, _ = _run(["info@corp-vm.com", "sales@corp-vm.com"])
    assert results["info@corp-vm.com"].status == "risky"  # exists, but a shared inbox
    assert results["sales@corp-vm.com"].status == "invalid"  # does not exist


def test_server_that_hangs_up_often_still_gets_every_answer(smtp_env, monkeypatch):  # noqa: F811
    """Gmail closes the connection every so often; that must not leave the rest Unknown."""
    monkeypatch.setattr(be, "check_dns_mx", _dns_map({"corp-vm.com": "127.0.0.1"}))
    emails = [f"user{i}@corp-vm.com" for i in range(300)]
    with FakeSmtpServer(
        "127.0.0.1", smtp_env, domains={"corp-vm.com": {"mailboxes": {f"user{i}" for i in range(150)}}},
        rcpts_per_connection=12,
    ):
        results, _ = _run(emails)
    statuses = [r.status for r in results.values()]
    assert statuses.count("valid") == 150 and statuses.count("invalid") == 150


def test_greylisted_catch_all_domain_is_not_called_valid(smtp_env, monkeypatch):  # noqa: F811
    """The made-up recipient is greylisted too: asking about the same one again finds the truth."""
    monkeypatch.setenv("BULK_GREYLIST_RETRY_DELAY_SECONDS", "1")
    get_settings.cache_clear()
    monkeypatch.setattr(be, "check_dns_mx", _dns_map({"grey-vm.com": "127.0.0.1"}))
    monkeypatch.setattr(be, "GREYLIST_SECOND_RETRY_SECONDS", 1)
    domains = {"grey-vm.com": {"greylist_once": True, "catch_all": True}}
    with FakeSmtpServer("127.0.0.1", smtp_env, domains=domains):
        results, _ = _run(["ann@grey-vm.com"])
    assert results["ann@grey-vm.com"].status != "valid"


def test_greylisted_addresses_get_a_second_retry(smtp_env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("BULK_GREYLIST_RETRY_DELAY_SECONDS", "1")
    get_settings.cache_clear()
    monkeypatch.setattr(be, "GREYLIST_SECOND_RETRY_SECONDS", 2)
    monkeypatch.setattr(be, "check_dns_mx", _dns_map({"grey-vm.com": "127.0.0.1"}))
    domains = {"grey-vm.com": {"greylist": True, "mailboxes": {"ann"}}}
    with FakeSmtpServer("127.0.0.1", smtp_env, domains=domains):
        original = be.probe_domain_session
        calls = []

        def probe(*args, **kwargs):
            calls.append(1)
            if len(calls) == 3:  # first try + first retry are refused
                domains["grey-vm.com"]["greylist"] = False
            return original(*args, **kwargs)

        monkeypatch.setattr(be, "probe_domain_session", probe)
        results, _ = _run(["ann@grey-vm.com"])
    assert len(calls) == 3
    assert results["ann@grey-vm.com"].status == "valid"


def test_one_accepted_made_up_mailbox_is_not_a_catch_all(monkeypatch):
    replies = iter(["accepted", "rejected"])
    monkeypatch.setattr(
        catchall_check, "probe_mailbox",
        lambda *a: smtp_check.SmtpResult(status=next(replies), reason=None, confident=True),
    )
    assert catchall_check._probe_catch_all("corp-vm.com", [{"host": "mx"}]).value is None


def _outlook(smtp_env, monkeypatch, control: str, mailboxes: set[str]):  # noqa: F811
    monkeypatch.setenv("SMTP_PROBE_MAJOR_PROVIDERS", "hotmail.com,outlook.com")
    monkeypatch.setenv("SMTP_CONTROL_MAILBOXES", control)
    get_settings.cache_clear()
    monkeypatch.setattr(be, "check_dns_mx", _dns_map({"hotmail.com": "127.0.0.1"}))
    domains = {
        "hotmail.com": {"mailboxes": mailboxes, "reject": OUTLOOK_REJECT},
        "outlook.com": {"mailboxes": {"our.checks"}, "reject": OUTLOOK_REJECT},
    }
    with FakeSmtpServer("127.0.0.1", smtp_env, domains=domains):
        results, _ = _run(["real@hotmail.com", "fake@hotmail.com"])
    return {e: r.status for e, r in results.items()}


def test_control_mailbox_settles_outlooks_ambiguous_refusal(smtp_env, monkeypatch):  # noqa: F811
    # Our own mailbox is accepted, so "mailbox unavailable" is about the address
    assert _outlook(smtp_env, monkeypatch, "our.checks@outlook.com", {"real"}) == {
        "real@hotmail.com": "valid",
        "fake@hotmail.com": "invalid",
    }


def test_refused_control_mailbox_means_we_are_blocked(smtp_env, monkeypatch):  # noqa: F811
    # Even a mailbox we own is refused: never call anyone invalid
    got = _outlook(smtp_env, monkeypatch, "closed@outlook.com", set())
    assert set(got.values()) == {"unknown"}


def test_without_a_control_mailbox_the_refusal_stays_unknown(smtp_env, monkeypatch):  # noqa: F811
    assert _outlook(smtp_env, monkeypatch, "", {"real"})["fake@hotmail.com"] == "unknown"
