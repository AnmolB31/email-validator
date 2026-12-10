"""Bulk engine tests against a real (local, fake) SMTP server."""

from __future__ import annotations

import time

import pytest

from app.config import get_settings
from app.services import bulk_engine as be
from app.services import smtp_check
from app.services.dns_check import DnsResult

from .fake_smtp import FakeSmtpServer, free_port


def _loopback_alias_available(address: str) -> bool:
    """Linux routes all of 127.0.0.0/8; macOS only 127.0.0.1 unless aliased."""
    import socket

    sock = socket.socket()
    try:
        sock.bind((address, 0))
        return True
    except OSError:
        return False
    finally:
        sock.close()


needs_loopback_aliases = pytest.mark.skipif(
    not (_loopback_alias_available("127.0.0.2") and _loopback_alias_available("127.0.0.3")),
    reason="needs 127.0.0.2/127.0.0.3 (macOS: sudo ifconfig lo0 alias 127.0.0.2 up; same for .3)",
)


def _dns_map(mapping: dict[str, str | None]):
    """domain -> MX host ('127.0.0.1'), None for NXDOMAIN, '' for no MX."""

    def lookup(domain: str) -> DnsResult:
        if domain not in mapping or mapping[domain] is None:
            return DnsResult(
                domain_ok=False,
                mx_ok=False,
                domain_reason="Domain does not exist (NXDOMAIN)",
                mx_reason="No MX records because domain does not exist",
            )
        host = mapping[domain]
        if host == "":
            return DnsResult(domain_ok=True, mx_ok=False, mx_reason="No usable MX hosts found")
        return DnsResult(domain_ok=True, mx_ok=True, hosts=[{"host": host, "preference": 10}])

    return lookup


@pytest.fixture
def smtp_env(monkeypatch):
    port = free_port()
    monkeypatch.setenv("SMTP_CHECK_ENABLED", "true")
    monkeypatch.setenv("SMTP_PORT", str(port))
    monkeypatch.setenv("SMTP_TIMEOUT_SECONDS", "1")
    monkeypatch.setenv("VALID_REQUIRES_SMTP_CONFIRMATION", "false")
    monkeypatch.setenv("BULK_GREYLIST_RETRY_DELAY_SECONDS", "0")
    get_settings.cache_clear()
    smtp_check.clear_smtp_cache()
    yield port
    smtp_check.clear_smtp_cache()
    get_settings.cache_clear()


def _run(emails: list[str]) -> tuple[dict[str, object], be.BulkEngine]:
    engine = be.BulkEngine()
    out = {}
    for batch in engine.run(emails):
        for idx, result in batch:
            assert idx not in out, "row emitted twice"
            out[idx] = result
    assert sorted(out) == list(range(len(emails))), "every row must get a result"
    return {emails[i]: r for i, r in out.items()}, engine


def test_engine_classifies_full_mix(smtp_env, monkeypatch):
    domains = {
        "corp-vm.com": {"mailboxes": {"alice", "bob"}},
        "catchall-vm.com": {"catch_all": True},
        "grey-vm.com": {"greylist": True},
    }
    monkeypatch.setattr(
        be,
        "check_dns_mx",
        _dns_map(
            {
                "corp-vm.com": "127.0.0.1",
                "catchall-vm.com": "127.0.0.1",
                "grey-vm.com": "127.0.0.1",
                "gmail.com": "127.0.0.1",
                "gmal.com": "127.0.0.1",
                "mailinator.com": "127.0.0.1",
                "nomx-vm.com": "",
            }
        ),
    )
    emails = [
        "alice@corp-vm.com",
        "zed@corp-vm.com",
        "info@corp-vm.com",
        "anyone@catchall-vm.com",
        "maybe@grey-vm.com",
        "priya.sharma@gmail.com",
        "smehta@gmal.com",
        "temp@mailinator.com",
        "ghost@nowhere-vm.com",
        "user@nomx-vm.com",
        "not-an-email",
    ]
    with FakeSmtpServer("127.0.0.1", smtp_env, domains=domains) as server:
        results, engine = _run(emails)

    st = {e: (r.status, r.confidence) for e, r in results.items()}
    assert st["alice@corp-vm.com"] == ("valid", "high")
    assert st["zed@corp-vm.com"][0] == "invalid"
    assert st["info@corp-vm.com"][0] == "invalid"  # a role mailbox is checked too: this one is closed
    assert st["anyone@catchall-vm.com"][0] == "risky"
    assert results["anyone@catchall-vm.com"].catch_all is True
    assert st["maybe@grey-vm.com"][0] == "unknown"
    assert st["priya.sharma@gmail.com"] == ("valid", "medium")
    assert st["smehta@gmal.com"][0] in {"risky", "invalid"}  # never "valid"
    assert results["smehta@gmal.com"].did_you_mean == "smehta@gmail.com"
    assert st["temp@mailinator.com"][0] == "risky"
    assert st["ghost@nowhere-vm.com"][0] == "invalid"
    assert st["user@nomx-vm.com"][0] == "invalid"
    assert st["not-an-email"][0] == "invalid"
    # corp, catchall, grey, gmal are probed; gmail.com / disposable never are
    assert engine.stats.smtp_domains == 4


def test_engine_reuses_one_session_per_domain_chunk(smtp_env, monkeypatch):
    monkeypatch.setattr(be, "check_dns_mx", _dns_map({"corp-vm.com": "127.0.0.1"}))
    monkeypatch.setenv("BULK_SMTP_SESSIONS_PER_DOMAIN", "2")
    monkeypatch.setenv("BULK_SMTP_RCPTS_PER_TRANSACTION", "10")
    get_settings.cache_clear()
    mailboxes = {f"user{i}" for i in range(0, 200, 2)}
    emails = [f"user{i}@corp-vm.com" for i in range(200)]
    with FakeSmtpServer("127.0.0.1", smtp_env, domains={"corp-vm.com": {"mailboxes": mailboxes}}) as server:
        results, engine = _run(emails)
        connections = server.connections

    assert connections == 2  # two parallel sessions, not 200 connections
    assert engine.stats.smtp_rcpts == 200 + 2  # + one catch-all probe per session
    valid = [e for e, r in results.items() if r.status == "valid"]
    invalid = [e for e, r in results.items() if r.status == "invalid"]
    assert len(valid) == 100 and len(invalid) == 100


@needs_loopback_aliases
def test_blackholed_mx_costs_one_timeout_not_one_per_address(smtp_env, monkeypatch):
    # 40 domains share one MX host that never answers on port 25
    mapping = {f"d{i}-vm.com": "127.0.0.2" for i in range(40)}
    monkeypatch.setattr(be, "check_dns_mx", _dns_map(mapping))
    monkeypatch.setenv("BULK_SMTP_CONCURRENCY", "4")
    get_settings.cache_clear()
    emails = [f"person{j}@d{i}-vm.com" for i in range(40) for j in range(5)]
    with FakeSmtpServer("127.0.0.2", smtp_env, blackhole=True, blackhole_hold=5) as server:
        t0 = time.monotonic()
        results, _ = _run(emails)
        elapsed = time.monotonic() - t0
        connections = server.connections

    # At most one attempt per concurrent worker before the host is marked dead
    assert connections <= 4
    assert elapsed < 6
    assert all(r.status == "valid" and r.confidence == "medium" for r in results.values())


@needs_loopback_aliases
def test_circuit_breaker_stops_probing_when_port_25_blocked(smtp_env, monkeypatch):
    """Every domain has its own MX host and all of them silently drop port 25."""
    import smtplib

    mapping = {f"x{i}-vm.com": f"mx.x{i}-vm.com" for i in range(300)}
    monkeypatch.setattr(be, "check_dns_mx", _dns_map(mapping))
    monkeypatch.setenv("BULK_SMTP_CONCURRENCY", "4")
    monkeypatch.setenv("BULK_SMTP_CIRCUIT_BREAKER_FAILURES", "5")
    get_settings.cache_clear()
    real_create = smtplib.socket.create_connection

    def to_blackhole(address, *a, **kw):
        host, port = address
        if str(host).startswith("mx."):
            host = "127.0.0.3"
        return real_create((host, port), *a, **kw)

    monkeypatch.setattr(smtplib.socket, "create_connection", to_blackhole)
    emails = [f"a@x{i}-vm.com" for i in range(300)]
    with FakeSmtpServer("127.0.0.3", smtp_env, blackhole=True, blackhole_hold=5) as server:
        t0 = time.monotonic()
        results, engine = _run(emails)
        elapsed = time.monotonic() - t0
        connections = server.connections

    assert engine.stats.smtp_port_blocked is True
    assert connections < 20  # not 300 timeouts
    assert elapsed < 8
    assert all(r.status == "valid" and r.confidence == "medium" for r in results.values())


def test_circuit_breaker_does_not_trip_when_some_servers_answer(smtp_env, monkeypatch):
    """Fast 'connection refused' failures must not hide working servers."""
    mapping = {f"ok{i}-vm.com": "127.0.0.1" for i in range(5)}
    mapping.update({f"rf{i}-vm.com": f"127.0.1.{i + 1}" for i in range(60)})
    monkeypatch.setattr(be, "check_dns_mx", _dns_map(mapping))
    monkeypatch.setenv("BULK_SMTP_CIRCUIT_BREAKER_FAILURES", "5")
    get_settings.cache_clear()
    emails = [f"rf@rf{i}-vm.com" for i in range(60)] + [f"alice@ok{i}-vm.com" for i in range(5)]
    domains = {f"ok{i}-vm.com": {"mailboxes": {"alice"}} for i in range(5)}
    with FakeSmtpServer("127.0.0.1", smtp_env, domains=domains, latency=0.05):
        results, engine = _run(emails)
    assert engine.stats.smtp_port_blocked is False
    assert all(results[f"alice@ok{i}-vm.com"].confidence == "high" for i in range(5))


def test_time_budget_bounds_job_duration(smtp_env, monkeypatch):
    monkeypatch.setattr(be, "check_dns_mx", _dns_map({"slow-vm.com": "127.0.0.1"}))
    monkeypatch.setenv("BULK_SMTP_TIME_BUDGET_SECONDS", "2")
    monkeypatch.setenv("BULK_SMTP_SESSIONS_PER_DOMAIN", "1")
    get_settings.cache_clear()
    emails = [f"u{i}@slow-vm.com" for i in range(500)]
    # 50 ms per reply -> 500 RCPTs would take 25 s
    with FakeSmtpServer(
        "127.0.0.1", smtp_env, domains={"slow-vm.com": {"catch_all": False}}, latency=0.05
    ):
        t0 = time.monotonic()
        results, engine = _run(emails)
        elapsed = time.monotonic() - t0

    assert elapsed < 5
    skipped = [r for r in results.values() if r.smtp_status == "skipped"]
    assert skipped, "rows after the budget should be classified without SMTP"
    # Rows the budget cut off were never checked: unknown (refunded), never "valid"
    assert all(r.status == "unknown" and r.sub_status == "timeout_exceeded" for r in skipped)
    assert all(r.status in {"valid", "invalid"} for r in results.values() if r not in skipped)


def test_strict_mode_keeps_unprobed_addresses_unknown(smtp_env, monkeypatch):
    monkeypatch.setenv("VALID_REQUIRES_SMTP_CONFIRMATION", "true")
    get_settings.cache_clear()
    monkeypatch.setattr(be, "check_dns_mx", _dns_map({"gmail.com": "127.0.0.1"}))
    results, _ = _run(["someone@gmail.com"])
    assert results["someone@gmail.com"].status == "unknown"


def test_smtp_disabled_still_returns_valid_for_clean_addresses(monkeypatch):
    monkeypatch.setenv("SMTP_CHECK_ENABLED", "false")
    monkeypatch.setenv("VALID_REQUIRES_SMTP_CONFIRMATION", "false")
    get_settings.cache_clear()
    monkeypatch.setattr(be, "check_dns_mx", _dns_map({"corp-vm.com": "127.0.0.1"}))
    try:
        results, engine = _run(["alice@corp-vm.com"])
        assert results["alice@corp-vm.com"].status == "valid"
        assert engine.stats.smtp_domains == 0
    finally:
        get_settings.cache_clear()


def test_greylisted_addresses_are_retried_once(smtp_env, monkeypatch):
    monkeypatch.setenv("BULK_GREYLIST_RETRY_DELAY_SECONDS", "1")
    get_settings.cache_clear()
    monkeypatch.setattr(be, "check_dns_mx", _dns_map({"grey-vm.com": "127.0.0.1"}))
    domains = {"grey-vm.com": {"greylist_once": True, "mailboxes": {"ann"}}}
    with FakeSmtpServer("127.0.0.1", smtp_env, domains=domains):
        results, engine = _run(["ann@grey-vm.com", "bob@grey-vm.com"])
    assert results["ann@grey-vm.com"].status == "valid"
    assert results["ann@grey-vm.com"].smtp_status == "accepted"
    assert results["bob@grey-vm.com"].status == "invalid"
    assert engine.stats.greylist_retried == 2


def test_sessions_per_mail_provider_are_capped(smtp_env, monkeypatch):
    monkeypatch.setenv("BULK_SMTP_MAX_SESSIONS_PER_MX_PROVIDER", "2")
    get_settings.cache_clear()
    mapping = {f"p{i}-vm.com": "127.0.0.1" for i in range(20)}
    monkeypatch.setattr(be, "check_dns_mx", _dns_map(mapping))
    domains = {d: {"mailboxes": {"a"}} for d in mapping}
    with FakeSmtpServer("127.0.0.1", smtp_env, domains=domains, latency=0.03) as server:
        results, _ = _run([f"a@{d}" for d in mapping])
        peak = server.max_active
    assert peak <= 2
    assert all(r.status == "valid" for r in results.values())


def test_noreply_and_trap_addresses_are_risky(smtp_env, monkeypatch):
    monkeypatch.setattr(be, "check_dns_mx", _dns_map({"corp-vm.com": "127.0.0.1"}))
    results, _ = _run(["noreply@corp-vm.com", "abuse@corp-vm.com"])
    assert results["noreply@corp-vm.com"].status == "risky"
    assert results["noreply@corp-vm.com"].sub_status == "do_not_mail"
    assert results["abuse@corp-vm.com"].sub_status == "possible_trap"


def test_catch_all_rows_get_a_quality_score(smtp_env, monkeypatch):
    monkeypatch.setattr(be, "check_dns_mx", _dns_map({"ca-vm.com": "127.0.0.1"}))
    with FakeSmtpServer("127.0.0.1", smtp_env, domains={"ca-vm.com": {"catch_all": True}}):
        results, _ = _run(["priya.sharma@ca-vm.com", "x8f7q2k9z1v3@ca-vm.com"])
    good = results["priya.sharma@ca-vm.com"].catch_all_score
    bad = results["x8f7q2k9z1v3@ca-vm.com"].catch_all_score
    assert good is not None and bad is not None and good > bad


def test_user_allow_and_block_lists_override(smtp_env, monkeypatch):
    from app.services.address_rules import UserRules

    monkeypatch.setattr(be, "check_dns_mx", _dns_map({"corp-vm.com": "127.0.0.1", "gmail.com": "127.0.0.1"}))
    rules = UserRules(allow=frozenset({"corp-vm.com"}), block=frozenset({"bad.guy@gmail.com"}))
    engine = be.BulkEngine(rules=rules)
    out = {}
    for batch in engine.run(["zed@corp-vm.com", "bad.guy@gmail.com", "good.guy@gmail.com"]):
        for idx, r in batch:
            out[r.email] = r
    assert out["zed@corp-vm.com"].status == "valid"
    assert out["zed@corp-vm.com"].sub_status == "allowed_by_your_list"
    assert out["bad.guy@gmail.com"].status == "invalid"
    assert out["good.guy@gmail.com"].status == "valid"
    assert engine.stats.smtp_domains == 0  # nothing needed probing


def test_mx_provider_key():
    from app.services.provider_policy import mx_provider_key

    assert mx_provider_key("aspmx.l.google.com") == "google.com"
    assert mx_provider_key("acme-in.mail.protection.outlook.com") == "outlook.com"
    assert mx_provider_key("mx1.zoho.co.in") == "zoho.co.in"


def test_major_provider_probing_can_be_enabled(smtp_env, monkeypatch):
    monkeypatch.setenv("SMTP_PROBE_MAJOR_PROVIDERS", "gmail.com")
    get_settings.cache_clear()
    monkeypatch.setattr(be, "check_dns_mx", _dns_map({"gmail.com": "127.0.0.1"}))
    with FakeSmtpServer("127.0.0.1", smtp_env, domains={"gmail.com": {"mailboxes": {"real"}}}):
        results, _ = _run(["real@gmail.com", "typo.name@gmail.com"])
    assert results["real@gmail.com"].confidence == "high"
    assert results["typo.name@gmail.com"].status == "invalid"
