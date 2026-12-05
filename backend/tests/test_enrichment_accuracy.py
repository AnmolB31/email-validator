"""Disposable-by-MX detection and cached, bounded domain-age lookups."""

from app.services import enrichment
from app.services.disposable_check import disposable_mx_provider


def test_new_burner_domain_detected_by_its_mx():
    # A domain not on the list, served by a known disposable service's mail host
    assert disposable_mx_provider([{"host": "mail.mailinator.com", "preference": 10}]) == "mailinator.com"


def test_legit_shared_mail_hosts_are_never_disposable():
    for host in (
        "aspmx.l.google.com",
        "acme-com.mail.protection.outlook.com",
        "mx1.improvmx.com",
        "mx.zoho.in",
        "mxa.mailgun.org",
    ):
        assert disposable_mx_provider([{"host": host, "preference": 1}]) is None, host


def test_domain_age_is_cached_per_registrable_domain(monkeypatch):
    enrichment.clear_domain_age_cache()
    calls = []

    def fake_fetch(domain):
        calls.append(domain)
        return 4000

    monkeypatch.setattr(enrichment, "_fetch_rdap_age", fake_fetch)
    assert enrichment.lookup_domain_age_days("acme-corp.co.uk") == 4000
    assert enrichment.lookup_domain_age_days("mail.acme-corp.co.uk") == 4000
    assert calls == ["acme-corp.co.uk"]
    enrichment.clear_domain_age_cache()


def test_domain_age_failures_are_cached_briefly_and_free_mail_skipped(monkeypatch):
    enrichment.clear_domain_age_cache()
    calls = []

    def failing_fetch(domain):
        calls.append(domain)
        return None

    monkeypatch.setattr(enrichment, "_fetch_rdap_age", failing_fetch)
    assert enrichment.lookup_domain_age_days("flaky-corp.com") is None
    assert enrichment.lookup_domain_age_days("flaky-corp.com") is None
    assert enrichment.lookup_domain_age_days("gmail.com") is None
    assert calls == ["flaky-corp.com"]
    enrichment.clear_domain_age_cache()
