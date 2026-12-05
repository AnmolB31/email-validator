"""SPF/DKIM/DMARC/MX and DNSBL checks against a fake DNS (no network)."""

from __future__ import annotations

import base64

import dns.exception
import dns.resolver
import pytest

from app.services import dns_auth, dnsbl
from app.services.dns_auth import (
    analyze_dkim,
    analyze_dmarc,
    analyze_mx,
    analyze_spf,
    check_dmarc,
    check_email_auth,
    normalize_domain,
)
from app.services.dnsbl import check_blacklists

TIMEOUT = object()
SERVFAIL = object()


class _Txt:
    def __init__(self, text: str):
        self.strings = [text[i : i + 255].encode() for i in range(0, len(text), 255)] or [b""]


class _Mx:
    def __init__(self, host: str, pref: int):
        self.exchange = host + "."
        self.preference = pref


class FakeResolver:
    def __init__(self, records: dict[tuple[str, str], object]):
        self.records = records

    def resolve(self, name: str, rtype: str):
        value = self.records.get((name.lower().rstrip("."), rtype))
        if value is TIMEOUT:
            raise dns.exception.Timeout()
        if value is SERVFAIL:
            raise dns.resolver.NoNameservers()
        if value is None:
            raise dns.resolver.NXDOMAIN()
        if rtype == "TXT":
            return [_Txt(v) for v in value]  # type: ignore[union-attr]
        if rtype == "MX":
            return [_Mx(h, p) for h, p in value]  # type: ignore[union-attr]
        return list(value)  # type: ignore[arg-type]


@pytest.fixture
def fake_dns(monkeypatch):
    records: dict[tuple[str, str], object] = {}
    resolver = FakeResolver(records)
    monkeypatch.setattr(dns_auth, "_resolver", lambda: resolver)
    monkeypatch.setattr(dnsbl, "_resolver", lambda: resolver)
    return records


def _rsa_b64(bits: int) -> str:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=bits).public_key()
    der = key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return base64.b64encode(der).decode()


# --- input ------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Example.COM", "example.com"),
        ("https://www.example.com/path?q=1", "www.example.com"),
        ("jane@example.com", "example.com"),
        ("example.com.", "example.com"),
        ("bücher.de", "xn--bcher-kva.de"),
        ("not a domain", None),
        ("1.2.3.4", None),
        ("-bad.com", None),
        ("", None),
    ],
)
def test_normalize_domain(raw, expected):
    assert normalize_domain(raw) == expected


# --- SPF --------------------------------------------------------------------


def test_spf_pass_counts_nested_lookups(fake_dns):
    fake_dns[("acme.com", "TXT")] = ["v=spf1 include:_spf.google.com mx -all"]
    fake_dns[("_spf.google.com", "TXT")] = ["v=spf1 include:_netblocks.google.com ~all"]
    fake_dns[("_netblocks.google.com", "TXT")] = ["v=spf1 ip4:1.2.3.0/24 ~all"]
    spf = analyze_spf("acme.com")
    assert spf["state"] == "pass" and spf["ok"]
    assert spf["dns_lookups"] == 3  # include + mx + nested include
    assert spf["all"] == "fail"


def test_spf_multiple_records_is_permerror(fake_dns):
    fake_dns[("acme.com", "TXT")] = ["v=spf1 -all", "v=spf1 mx -all", "google-site-verification=x"]
    spf = analyze_spf("acme.com")
    assert spf["state"] == "invalid" and not spf["ok"]


def test_spf_over_ten_lookups_is_invalid(fake_dns):
    includes = " ".join(f"include:s{i}.acme.com" for i in range(11))
    fake_dns[("acme.com", "TXT")] = [f"v=spf1 {includes} -all"]
    for i in range(11):
        fake_dns[(f"s{i}.acme.com", "TXT")] = ["v=spf1 ip4:1.1.1.1 -all"]
    spf = analyze_spf("acme.com")
    assert spf["state"] == "invalid"
    assert spf["dns_lookups"] == 11


def test_spf_plus_all_is_warning(fake_dns):
    fake_dns[("acme.com", "TXT")] = ["v=spf1 +all"]
    assert analyze_spf("acme.com")["state"] == "warning"


def test_spf_timeout_is_unknown_not_missing(fake_dns):
    fake_dns[("acme.com", "TXT")] = TIMEOUT
    spf = analyze_spf("acme.com")
    assert spf["state"] == "unknown"


def test_spf_missing(fake_dns):
    fake_dns[("acme.com", "TXT")] = ["some-other-verification=1"]
    assert analyze_spf("acme.com")["state"] == "missing"


def test_spf_exp_modifier_costs_no_lookup(fake_dns):
    fake_dns[("acme.com", "TXT")] = ["v=spf1 a/24 exp=explain.acme.com -all"]
    assert analyze_spf("acme.com")["dns_lookups"] == 1


# --- MX ---------------------------------------------------------------------


def test_null_mx(fake_dns):
    fake_dns[("acme.com", "MX")] = [("", 0)]
    mx = analyze_mx("acme.com")
    assert mx["state"] == "null_mx" and not mx["ok"]


def test_mx_host_that_does_not_resolve(fake_dns):
    fake_dns[("acme.com", "MX")] = [("mx.acme.com", 10)]
    mx = analyze_mx("acme.com")
    assert mx["state"] == "broken" and not mx["ok"]


def test_mx_found(fake_dns):
    fake_dns[("acme.com", "MX")] = [("mx2.acme.com", 20), ("mx1.acme.com", 10)]
    fake_dns[("mx1.acme.com", "A")] = ["203.0.113.5"]
    fake_dns[("mx2.acme.com", "A")] = ["203.0.113.6"]
    mx = analyze_mx("acme.com")
    assert mx["ok"] and mx["hosts"][0]["host"] == "mx1.acme.com"


# --- DKIM -------------------------------------------------------------------


def test_dkim_reports_real_key_size(fake_dns):
    fake_dns[("google._domainkey.acme.com", "TXT")] = [f"v=DKIM1; k=rsa; p={_rsa_b64(1024)}"]
    dkim = analyze_dkim("acme.com")
    assert dkim["ok"] and dkim["selectors"][0]["key_bits"] == 1024
    assert any("2048" in i for i in dkim["issues"])


def test_dkim_custom_selector_missing_is_definitive(fake_dns):
    dkim = analyze_dkim("acme.com", "mycorp2024")
    assert dkim["state"] == "missing" and dkim["checked_selectors"] == ["mycorp2024"]


def test_dkim_not_found_on_common_selectors_is_not_missing(fake_dns):
    dkim = analyze_dkim("acme.com")
    assert dkim["state"] == "not_found"


def test_dkim_revoked_key(fake_dns):
    fake_dns[("default._domainkey.acme.com", "TXT")] = ["v=DKIM1; p="]
    dkim = analyze_dkim("acme.com")
    assert not dkim["ok"] and dkim["selectors"][0]["revoked"]


# --- DMARC ------------------------------------------------------------------


def test_dmarc_enforced(fake_dns):
    fake_dns[("_dmarc.acme.com", "TXT")] = ["v=DMARC1; p=reject; rua=mailto:d@acme.com"]
    d = analyze_dmarc("acme.com")
    assert d["state"] == "enforced" and d["effective_policy"] == "reject"


def test_dmarc_subdomain_inherits_sp(fake_dns):
    fake_dns[("_dmarc.acme.co.uk", "TXT")] = ["v=DMARC1; p=reject; sp=quarantine; rua=mailto:d@acme.co.uk"]
    d = analyze_dmarc("mail.acme.co.uk")
    assert d["inherited_from"] == "acme.co.uk"
    assert d["effective_policy"] == "quarantine"


def test_dmarc_invalid_policy_and_duplicates(fake_dns):
    fake_dns[("_dmarc.a.com", "TXT")] = ["v=DMARC1; p=block"]
    assert analyze_dmarc("a.com")["state"] == "invalid"
    fake_dns[("_dmarc.b.com", "TXT")] = ["v=DMARC1; p=none", "v=DMARC1; p=reject"]
    assert analyze_dmarc("b.com")["state"] == "invalid"


def test_dmarc_requires_v_tag_first(fake_dns):
    fake_dns[("_dmarc.acme.com", "TXT")] = ["p=reject; v=DMARC1"]
    assert analyze_dmarc("acme.com")["state"] == "missing"


def test_check_dmarc_lookup_failure_is_not_missing(fake_dns):
    fake_dns[("_dmarc.acme.com", "TXT")] = SERVFAIL
    d = check_dmarc("acme.com")
    assert d["state"] == "unknown" and d["present"] is False
    assert "failed" in d["recommendations"][0]


# --- combined ---------------------------------------------------------------


def test_check_email_auth_full_marks(fake_dns):
    fake_dns[("acme.com", "MX")] = [("mx.acme.com", 10)]
    fake_dns[("mx.acme.com", "A")] = ["203.0.113.5"]
    fake_dns[("acme.com", "TXT")] = ["v=spf1 mx -all"]
    fake_dns[("selector1._domainkey.acme.com", "TXT")] = [f"v=DKIM1; p={_rsa_b64(2048)}"]
    fake_dns[("_dmarc.acme.com", "TXT")] = ["v=DMARC1; p=reject; rua=mailto:d@acme.com"]
    r = check_email_auth("https://acme.com")
    assert r["ok"] and r["domain"] == "acme.com"
    assert r["score"] == 100 and r["grade"] == "A" and r["complete"]


def test_check_email_auth_flags_incomplete(fake_dns):
    fake_dns[("acme.com", "TXT")] = TIMEOUT
    r = check_email_auth("acme.com")
    assert r["complete"] is False and "SPF" in r["incomplete_checks"]


# --- DNSBL ------------------------------------------------------------------


def test_dnsbl_clean_ip(fake_dns):
    r = check_blacklists("8.8.4.4")
    assert r["ok"] and r["listed_count"] == 0 and r["complete"]
    assert r["summary"].startswith("Not listed")


def test_dnsbl_listed_with_meaning(fake_dns):
    fake_dns[("4.4.8.8.zen.spamhaus.org", "A")] = ["127.0.0.4"]
    r = check_blacklists("8.8.4.4")
    assert r["listed_count"] == 1
    assert "XBL" in r["listed"][0]["meaning"]


def test_spamhaus_refusal_is_not_a_listing(fake_dns):
    fake_dns[("4.4.8.8.zen.spamhaus.org", "A")] = ["127.255.255.254"]
    r = check_blacklists("8.8.4.4")
    assert r["listed_count"] == 0
    assert "zen.spamhaus.org" in r["unknown"]
    assert not r["complete"]


def test_nxdomain_hijack_is_not_a_listing(fake_dns):
    fake_dns[("4.4.8.8.bl.spamcop.net", "A")] = ["92.242.132.24"]
    r = check_blacklists("8.8.4.4")
    assert r["listed_count"] == 0 and "bl.spamcop.net" in r["unknown"]


def test_private_ip_rejected():
    r = check_blacklists("192.168.1.10")
    assert r["ok"] is False


def test_garbage_target_rejected():
    assert check_blacklists("not a target!!")["ok"] is False


def test_domain_checks_ips_and_domain_lists(fake_dns):
    fake_dns[("acme.com", "A")] = ["93.184.216.34"]
    fake_dns[("acme.com.dbl.spamhaus.org", "A")] = ["127.0.1.2"]
    r = check_blacklists("acme.com")
    assert r["ip"] == "93.184.216.34" and r["resolved_from"] == "acme.com"
    assert any(item["zone"] == "dbl.spamhaus.org" for item in r["listed"])


def test_ipv6_only_queries_ipv6_capable_zones(fake_dns):
    r = check_blacklists("2001:4860:4860::8888")
    zones = {item["zone"] for item in r["results"]}
    assert zones == {"zen.spamhaus.org"}


def test_dqs_key_used_but_never_shown(fake_dns, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("SPAMHAUS_DQS_KEY", "secretkey123")
    get_settings.cache_clear()
    try:
        fake_dns[("4.4.8.8.secretkey123.zen.dq.spamhaus.net", "A")] = ["127.0.0.2"]
        r = check_blacklists("8.8.4.4")
        assert r["listed"][0]["zone"] == "zen.spamhaus.org"
        assert "secretkey123" not in repr(r)
    finally:
        monkeypatch.delenv("SPAMHAUS_DQS_KEY")
        get_settings.cache_clear()
