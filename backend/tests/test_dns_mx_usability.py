"""Domains whose MX cannot receive mail must be invalid, not 'valid (medium)'."""

from __future__ import annotations

import os

import dns.exception
import dns.resolver
import pytest

os.environ["SMTP_CHECK_ENABLED"] = "false"

from app.config import get_settings  # noqa: E402
from app.services import dns_check  # noqa: E402
from app.services.validator import validate_email_address  # noqa: E402

TIMEOUT = object()


class _Mx:
    def __init__(self, host: str, pref: int):
        self.exchange = (host + ".") if host else "."
        self.preference = pref


class FakeResolver:
    def __init__(self, records):
        self.records = records

    def resolve(self, name, rtype):
        value = self.records.get((name.lower().rstrip("."), rtype))
        if value is TIMEOUT:
            raise dns.exception.Timeout()
        if value is None:
            # name exists if any record type is defined for it
            if any(k[0] == name.lower().rstrip(".") for k in self.records):
                raise dns.resolver.NoAnswer()
            raise dns.resolver.NXDOMAIN()
        if rtype == "MX":
            return [_Mx(h, p) for h, p in value]
        return list(value)


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setenv("SMTP_CHECK_ENABLED", "false")
    get_settings.cache_clear()
    records: dict = {}
    monkeypatch.setattr(dns_check, "make_resolver", lambda: FakeResolver(records))
    dns_check.clear_dns_cache()
    yield records
    dns_check.clear_dns_cache()
    get_settings.cache_clear()


def test_healthy_mx_is_valid(fake):
    fake[("acme-corp.com", "MX")] = [("mx.acme-corp.com", 10)]
    fake[("mx.acme-corp.com", "A")] = ["93.184.216.34"]
    r = validate_email_address("jane.doe@acme-corp.com")
    assert r.mx_valid and r.status == "valid"


def test_mx_pointing_at_localhost_is_invalid(fake):
    fake[("parked-corp.com", "MX")] = [("localhost", 0)]
    fake[("localhost", "A")] = ["127.0.0.1"]
    r = validate_email_address("jane@parked-corp.com")
    assert not r.mx_valid
    assert r.status == "invalid" and r.confidence == "high"


def test_mx_host_that_does_not_exist_is_invalid(fake):
    fake[("dead-corp.com", "MX")] = [("mx.gone-provider.com", 10)]
    r = validate_email_address("jane@dead-corp.com")
    assert r.status == "invalid"
    assert "do not resolve" in (r.checks["mx"]["reason"] or "")


def test_second_mx_host_rescues_domain(fake):
    fake[("half-corp.com", "MX")] = [("mx1.gone.com", 10), ("mx2.half-corp.com", 20)]
    fake[("mx2.half-corp.com", "A")] = ["93.184.216.34"]
    r = validate_email_address("jane@half-corp.com")
    assert r.mx_valid


def test_mx_host_lookup_timeout_is_not_penalised(fake):
    fake[("slow-corp.com", "MX")] = [("mx.slow-corp.com", 10)]
    fake[("mx.slow-corp.com", "A")] = TIMEOUT
    fake[("mx.slow-corp.com", "AAAA")] = TIMEOUT
    r = validate_email_address("jane@slow-corp.com")
    assert r.mx_valid and r.status != "invalid"


def test_null_mx_is_invalid_with_clear_reason(fake):
    fake[("nomail-corp.com", "MX")] = [("", 0)]
    r = validate_email_address("jane@nomail-corp.com")
    assert r.status == "invalid"
    assert "null MX" in (r.checks["mx"]["reason"] or "")


def test_implicit_mx_on_private_ip_is_not_usable(fake):
    fake[("intranet-corp.com", "A")] = ["10.0.0.5"]
    r = validate_email_address("jane@intranet-corp.com")
    assert not r.mx_valid and r.status == "invalid"


def test_implicit_mx_on_public_ip_is_usable(fake):
    fake[("tiny-corp.com", "A")] = ["93.184.216.34"]
    r = validate_email_address("jane@tiny-corp.com")
    assert r.mx_valid
