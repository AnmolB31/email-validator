"""Domain + MX lookup used by every validation.

An address is only deliverable if its domain names at least one mail host
that resolves to a *public* IP address. Besides NXDOMAIN and missing MX, this
catches null MX (RFC 7505), MX hosts that do not exist, and parked domains
whose MX points at localhost / private addresses.
"""

from collections import OrderedDict
import ipaddress
import time
from dataclasses import dataclass, field
from threading import Lock

import dns.exception
import dns.resolver

from app.services.dns_resolver import make_resolver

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
    if is_definite_dns(result):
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


def is_definite_dns(result: DnsResult) -> bool:
    """False for a transient failure (timeout, SERVFAIL): never cached, worth one retry."""
    reasons = " ".join((result.domain_reason or "", result.mx_reason or "")).lower()
    return not any(marker in reasons for marker in _DNS_CACHE_TRANSIENT_MARKERS)


def _host_verdict(host: str, resolver: dns.resolver.Resolver) -> str:
    """ok = resolves to a public IP · bad = does not resolve / only non-public IPs
    · unknown = lookup failed (do not penalise transient errors)."""
    try:
        literal = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        literal = None
    if literal is not None:
        return "ok" if literal.is_global else "bad"

    errors = 0
    seen_any = False
    for rtype in ("A", "AAAA"):
        try:
            answers = resolver.resolve(host, rtype)
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
            continue
        except Exception:  # noqa: BLE001 - timeout / SERVFAIL
            errors += 1
            continue
        for rdata in answers:
            seen_any = True
            try:
                if ipaddress.ip_address(str(rdata)).is_global:
                    return "ok"
            except ValueError:
                continue
    if errors and not seen_any:
        return "unknown"
    return "bad"


def _check_mx_hosts(domain: str, hosts: list[dict], resolver: dns.resolver.Resolver) -> DnsResult:
    """Stop at the first usable host (usually the first one), max 3 hosts."""
    verdicts = []
    for host in hosts[:3]:
        verdict = _host_verdict(host["host"], resolver)
        if verdict == "ok":
            return DnsResult(domain_ok=True, mx_ok=True, hosts=hosts)
        verdicts.append(verdict)
    if "unknown" in verdicts:
        # Could not confirm either way; let SMTP / scoring treat it as reachable.
        return DnsResult(domain_ok=True, mx_ok=True, hosts=hosts)
    return DnsResult(
        domain_ok=True,
        mx_ok=False,
        hosts=[],
        domain_reason=None,
        mx_reason=(
            "No usable mail server: MX host(s) "
            + ", ".join(h["host"] for h in hosts[:3])
            + " do not resolve to a public IP address"
        ),
    )


def _lookup_dns_mx(domain: str) -> DnsResult:
    resolver = make_resolver()

    try:
        # Confirm domain resolves somehow (A/AAAA or MX). Prefer MX lookup path.
        answers = resolver.resolve(domain, "MX")
        hosts: list[dict] = []
        null_mx = False
        for rdata in answers:
            host = str(rdata.exchange).rstrip(".").lower()
            if host:
                hosts.append({"host": host, "preference": int(rdata.preference)})
            else:
                null_mx = True
        hosts.sort(key=lambda item: item["preference"])
        if not hosts:
            return DnsResult(
                domain_ok=True,
                mx_ok=False,
                hosts=[],
                domain_reason=None,
                mx_reason=(
                    "Domain publishes a null MX (RFC 7505): it accepts no email"
                    if null_mx
                    else "No usable MX hosts found"
                ),
            )
        return _check_mx_hosts(domain, hosts, resolver)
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


def _any_public(answers) -> bool:
    for rdata in answers:
        try:
            if ipaddress.ip_address(str(rdata)).is_global:
                return True
        except ValueError:
            continue
    return False


def _fallback_a_record(domain: str, resolver: dns.resolver.Resolver) -> DnsResult:
    transient_reason = None
    try:
        a_answers = resolver.resolve(domain, "A")
        hosts = [{"host": domain, "preference": 0}]
        if a_answers and _any_public(a_answers):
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
        if aaaa_answers and _any_public(aaaa_answers):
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
