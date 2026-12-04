from app.services import catchall_check, dns_check
from app.services.catchall_check import CatchAllResult
from app.services.dns_check import DnsResult
from app.services.smtp_check import SmtpResult


def test_dns_cache_reuses_results_without_sharing_mutable_hosts(monkeypatch):
    dns_check.clear_dns_cache()
    lookups = 0

    def lookup(domain: str) -> DnsResult:
        nonlocal lookups
        lookups += 1
        return DnsResult(
            domain_ok=True,
            mx_ok=True,
            hosts=[{"host": "mx.example.com", "preference": 10}],
        )

    monkeypatch.setattr(dns_check, "_lookup_dns_mx", lookup)

    try:
        first = dns_check.check_dns_mx("Example.com")
        first.hosts[0]["host"] = "mutated.example.com"
        second = dns_check.check_dns_mx("example.com.")

        assert lookups == 1
        assert second.hosts[0]["host"] == "mx.example.com"
    finally:
        dns_check.clear_dns_cache()


def test_dns_transient_results_are_not_cached(monkeypatch):
    dns_check.clear_dns_cache()
    lookups = 0

    def lookup(domain: str) -> DnsResult:
        nonlocal lookups
        lookups += 1
        return DnsResult(
            domain_ok=False,
            mx_ok=False,
            domain_reason="DNS lookup timed out",
            mx_reason="MX lookup timed out",
        )

    monkeypatch.setattr(dns_check, "_lookup_dns_mx", lookup)
    try:
        dns_check.check_dns_mx("example.com")
        dns_check.check_dns_mx("example.com")

        assert lookups == 2
    finally:
        dns_check.clear_dns_cache()


def test_catch_all_cache_reuses_conclusive_domain_probe(monkeypatch):
    catchall_check.clear_catch_all_cache()
    monkeypatch.setenv("SMTP_CHECK_ENABLED", "true")
    from app.config import get_settings

    get_settings.cache_clear()
    probes = 0

    def probe(email: str, mx_hosts: list[dict]) -> SmtpResult:
        nonlocal probes
        probes += 1
        return SmtpResult(status="rejected", reason="unknown mailbox", confident=True)

    monkeypatch.setattr(catchall_check, "is_major_mailbox_provider", lambda domain: False)
    monkeypatch.setattr(catchall_check, "probe_mailbox", probe)

    try:
        first = catchall_check.check_catch_all(
            "example.com",
            [{"host": "mx.example.com", "preference": 10}],
            "accepted",
        )
        second = catchall_check.check_catch_all(
            "EXAMPLE.COM",
            [{"host": "mx.example.com", "preference": 10}],
            "rejected",
        )

        assert first.value is False
        assert second.value is False
        assert probes == 1
    finally:
        catchall_check.clear_catch_all_cache()
        get_settings.cache_clear()
