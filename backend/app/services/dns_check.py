from collections import OrderedDict
import time
from dataclasses import dataclass, field
from threading import Lock

import dns.exception
import dns.resolver

from app.config import get_settings

_DNS_CACHE_TTL_SECONDS = 60
_DNS_CACHE_MAX_ENTRIES = 8192
_DNS_CACHE_TRANSIENT_MARKERS = (
    "timed out",
    "inconclusive",
    "failed",
    "nameservers",
)
_dns_cache: OrderedDict[str, tuple[float, "DnsResult"]] = OrderedDict()
_dns_cache_lock = Lock()


@dataclass
class DnsResult:
    domain_ok: bool
    mx_ok: bool
    hosts: list[dict] = field(default_factory=list)
    domain_reason: str | None = None
    mx_reason: str | None = None


def check_dns_mx(domain: str) -> DnsResult:
    normalized_domain = domain.strip().lower().rstrip(".")
    now = time.monotonic()
    with _dns_cache_lock:
        cached = _dns_cache.get(normalized_domain)
        if cached:
            expires_at, result = cached
            if expires_at > now:
                _dns_cache.move_to_end(normalized_domain)
                return _copy_dns_result(result)
            del _dns_cache[normalized_domain]

    result = _lookup_dns_mx(normalized_domain)
    if _cacheable_dns_result(result):
        with _dns_cache_lock:
            _dns_cache[normalized_domain] = (
                time.monotonic() + _DNS_CACHE_TTL_SECONDS,
                _copy_dns_result(result),
            )
            _dns_cache.move_to_end(normalized_domain)
            while len(_dns_cache) > _DNS_CACHE_MAX_ENTRIES:
                _dns_cache.popitem(last=False)
    return result


def clear_dns_cache() -> None:
    with _dns_cache_lock:
        _dns_cache.clear()


def _copy_dns_result(result: DnsResult) -> DnsResult:
    return DnsResult(
        domain_ok=result.domain_ok,
        mx_ok=result.mx_ok,
        hosts=[host.copy() for host in result.hosts],
        domain_reason=result.domain_reason,
        mx_reason=result.mx_reason,
    )


def _cacheable_dns_result(result: DnsResult) -> bool:
    reasons = " ".join((result.domain_reason or "", result.mx_reason or "")).lower()
    if any(marker in reasons for marker in _DNS_CACHE_TRANSIENT_MARKERS):
        return False
    return result.mx_ok or "nxdomain" in reasons or (
        result.domain_ok
        and not result.mx_ok
        and "no mx" in reasons
    )


def _lookup_dns_mx(domain: str) -> DnsResult:
    settings = get_settings()
    resolver = dns.resolver.Resolver()
    resolver.lifetime = settings.dns_timeout_seconds
    resolver.timeout = settings.dns_timeout_seconds

    try:
        # Confirm domain resolves somehow (A/AAAA or MX). Prefer MX lookup path.
        answers = resolver.resolve(domain, "MX")
        hosts: list[dict] = []
        for rdata in answers:
            host = str(rdata.exchange).rstrip(".").lower()
            if host:
                hosts.append({"host": host, "preference": int(rdata.preference)})
        hosts.sort(key=lambda item: item["preference"])
        if not hosts:
            return DnsResult(
                domain_ok=True,
                mx_ok=False,
                hosts=[],
                domain_reason=None,
                mx_reason="No usable MX hosts found",
            )
        return DnsResult(
            domain_ok=True,
            mx_ok=True,
            hosts=hosts,
            domain_reason=None,
            mx_reason=None,
        )
    except dns.resolver.NXDOMAIN:
        return DnsResult(
            domain_ok=False,
            mx_ok=False,
            hosts=[],
            domain_reason="Domain does not exist (NXDOMAIN)",
            mx_reason="No MX records because domain does not exist",
        )
    except dns.resolver.NoAnswer:
        # Domain may still exist without MX; try A/AAAA as fallback mail host.
        return _fallback_a_record(domain, resolver)
    except dns.resolver.NoNameservers:
        return DnsResult(
            domain_ok=False,
            mx_ok=False,
            hosts=[],
            domain_reason="No nameservers available for domain",
            mx_reason="MX lookup failed: no nameservers",
        )
    except dns.exception.Timeout:
        return DnsResult(
            domain_ok=False,
            mx_ok=False,
            hosts=[],
            domain_reason="DNS lookup timed out",
            mx_reason="MX lookup timed out",
        )
    except Exception as exc:  # noqa: BLE001 - convert network ambiguity to structured result
        return DnsResult(
            domain_ok=False,
            mx_ok=False,
            hosts=[],
            domain_reason=f"DNS lookup failed: {type(exc).__name__}",
            mx_reason="MX lookup could not be completed",
        )


def _fallback_a_record(domain: str, resolver: dns.resolver.Resolver) -> DnsResult:
    transient_reason = None
    try:
        a_answers = resolver.resolve(domain, "A")
        hosts = [{"host": domain, "preference": 0}]
        if a_answers:
            return DnsResult(
                domain_ok=True,
                mx_ok=True,
                hosts=hosts,
                domain_reason=None,
                mx_reason="No MX records; falling back to domain A record",
            )
    except dns.resolver.NoAnswer:
        pass
    except dns.resolver.NXDOMAIN:
        return DnsResult(
            domain_ok=False,
            mx_ok=False,
            hosts=[],
            domain_reason="Domain does not exist (NXDOMAIN)",
            mx_reason="No MX records because domain does not exist",
        )
    except dns.exception.Timeout:
        transient_reason = "A/AAAA fallback lookup timed out"
    except dns.resolver.NoNameservers:
        transient_reason = "A/AAAA fallback lookup had no nameservers"
    except Exception:  # noqa: BLE001
        transient_reason = "A/AAAA fallback lookup failed"

    try:
        aaaa_answers = resolver.resolve(domain, "AAAA")
        if aaaa_answers:
            return DnsResult(
                domain_ok=True,
                mx_ok=True,
                hosts=[{"host": domain, "preference": 0}],
                domain_reason=None,
                mx_reason="No MX records; falling back to domain AAAA record",
            )
    except dns.resolver.NoAnswer:
        pass
    except dns.resolver.NXDOMAIN:
        return DnsResult(
            domain_ok=False,
            mx_ok=False,
            hosts=[],
            domain_reason="Domain does not exist (NXDOMAIN)",
            mx_reason="No MX records because domain does not exist",
        )
    except dns.exception.Timeout:
        transient_reason = "A/AAAA fallback lookup timed out"
    except dns.resolver.NoNameservers:
        transient_reason = "A/AAAA fallback lookup had no nameservers"
    except Exception:  # noqa: BLE001
        transient_reason = "A/AAAA fallback lookup failed"

    if transient_reason:
        return DnsResult(
            domain_ok=True,
            mx_ok=False,
            hosts=[],
            domain_reason=transient_reason,
            mx_reason="Mail-route fallback lookup was inconclusive",
        )

    return DnsResult(
        domain_ok=True,
        mx_ok=False,
        hosts=[],
        domain_reason=None,
        mx_reason="Domain resolved but no MX or A/AAAA records usable for mail",
    )
