"""DNS blocklist (DNSBL / RHSBL) checks with correct return-code handling.

Why return codes matter: blocklists answer with an A record both when an IP is
listed *and* when they refuse the query. Spamhaus returns 127.255.255.254 to
queries that arrive through public resolvers (8.8.8.8, 1.1.1.1 …) — treating
every answer as "listed" would tell customers their clean IP is blacklisted.
Each zone below has its own interpreter; anything that is not a documented
"listed" code is reported as ``unknown`` with the reason.

Licensing: Spamhaus public mirrors are free for low-volume, non-commercial use
only. A commercial blacklist-check product needs a Spamhaus DQS key
(SPAMHAUS_DQS_KEY). Barracuda requires registering the querying DNS server.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import dns.exception
import dns.resolver

from app.config import get_settings
from app.services.dns_auth import _resolver, lookup_addresses, normalize_domain, organizational_domain

# (state, meaning): state ∈ listed | clean | unknown
Verdict = tuple[str, str | None]

_SPAMHAUS_ERRORS = {
    "127.255.255.252": "Spamhaus refused the query (typo in zone name)",
    "127.255.255.254": "Spamhaus refused the query: this server uses a public/open DNS resolver",
    "127.255.255.255": "Spamhaus refused the query: rate limit exceeded",
}

_ZEN_CODES = {
    "127.0.0.2": "SBL — Spamhaus spam source",
    "127.0.0.3": "CSS — Spamhaus low-reputation sender",
    "127.0.0.4": "XBL — exploited / infected host",
    "127.0.0.5": "XBL — exploited / infected host",
    "127.0.0.6": "XBL — exploited / infected host",
    "127.0.0.7": "XBL — exploited / infected host",
    "127.0.0.9": "DROP — hijacked / criminal network",
    "127.0.0.10": "PBL — end-user IP range, should not send mail directly (ISP-maintained)",
    "127.0.0.11": "PBL — end-user IP range, should not send mail directly",
}

_DBL_CODES = {
    "127.0.1.2": "Spam domain",
    "127.0.1.4": "Phishing domain",
    "127.0.1.5": "Malware domain",
    "127.0.1.6": "Botnet C&C domain",
    "127.0.1.102": "Abused legitimate domain (spam)",
    "127.0.1.103": "Abused legitimate redirector",
    "127.0.1.104": "Abused legitimate domain (phishing)",
    "127.0.1.105": "Abused legitimate domain (malware)",
    "127.0.1.106": "Abused legitimate domain (botnet C&C)",
}


def _spamhaus(codes_map: dict[str, str]) -> Callable[[list[str]], Verdict]:
    def interpret(answers: list[str]) -> Verdict:
        errors = [_SPAMHAUS_ERRORS[a] for a in answers if a in _SPAMHAUS_ERRORS]
        if errors:
            return "unknown", errors[0]
        if any(a == "127.0.1.255" for a in answers):
            return "unknown", "Spamhaus DBL does not accept IP queries"
        meanings = [codes_map[a] for a in answers if a in codes_map]
        if meanings:
            return "listed", "; ".join(dict.fromkeys(meanings))
        return "unknown", f"Unexpected answer {', '.join(answers)}"

    return interpret


def _generic(answers: list[str]) -> Verdict:
    """Most lists: 127.0.0.2–127.0.0.254 = listed; anything else is not an answer."""
    listed = []
    for a in answers:
        try:
            ip = ipaddress.ip_address(a)
        except ValueError:
            continue
        if ip in ipaddress.ip_network("127.0.0.0/24") and a not in {"127.0.0.0", "127.0.0.1", "127.0.0.255"}:
            listed.append(a)
    if listed:
        return "listed", "Listed"
    return "unknown", (
        f"Unexpected answer {', '.join(answers)} — the resolver may be rewriting "
        "NXDOMAIN or the list refused the query"
    )


def _surbl(answers: list[str]) -> Verdict:
    labels = {8: "phishing", 16: "malware", 64: "abuse/spam", 128: "cracked site"}
    for a in answers:
        if a == "127.0.0.1":
            return "unknown", "SURBL refused the query (access blocked)"
        if not a.startswith("127.0.0."):
            return "unknown", f"Unexpected answer {a}"
        bits = int(a.rsplit(".", 1)[1])
        found = [name for bit, name in labels.items() if bits & bit]
        if found:
            return "listed", "SURBL: " + ", ".join(found)
    return "unknown", f"Unexpected answer {', '.join(answers)}"


@dataclass(frozen=True)
class Zone:
    name: str  # shown to customers
    kind: str  # ip | domain
    ipv6: bool
    interpret: Callable[[list[str]], Verdict]
    query_zone: str = ""  # actual DNS zone if different (DQS)


def _zones() -> list[Zone]:
    key = (get_settings().spamhaus_dqs_key or "").strip()
    zen = f"{key}.zen.dq.spamhaus.net" if key else "zen.spamhaus.org"
    dbl = f"{key}.dbl.dq.spamhaus.net" if key else "dbl.spamhaus.org"
    return [
        Zone("zen.spamhaus.org", "ip", True, _spamhaus(_ZEN_CODES), zen),
        Zone("bl.spamcop.net", "ip", False, _generic),
        Zone("b.barracudacentral.org", "ip", False, _generic),
        Zone("psbl.surriel.com", "ip", False, _generic),
        Zone("bl.mailspike.net", "ip", False, _generic),
        Zone("dbl.spamhaus.org", "domain", False, _spamhaus(_DBL_CODES), dbl),
        Zone("multi.surbl.org", "domain", False, _surbl),
    ]


def _reverse_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> str:
    if ip.version == 4:
        return ".".join(reversed(str(ip).split(".")))
    return ".".join(reversed(ip.exploded.replace(":", "")))


def _query_zone(zone: Zone, label: str) -> Verdict:
    qname = f"{label}.{zone.query_zone or zone.name}"
    try:
        answers = [str(r) for r in _resolver().resolve(qname, "A")]
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return "clean", None
    except dns.exception.Timeout:
        return "unknown", "Blocklist did not answer in time"
    except dns.exception.DNSException as exc:
        return "unknown", f"DNS error: {type(exc).__name__}"
    return zone.interpret(answers)


def _parse_target(target: str) -> tuple[str, Any]:
    raw = (target or "").strip()
    try:
        ip = ipaddress.ip_address(raw.strip("[]"))
    except ValueError:
        domain = normalize_domain(raw)
        if not domain:
            raise ValueError("Enter a valid domain, IPv4 or IPv6 address") from None
        return "domain", domain
    if not ip.is_global:
        raise ValueError("Private or reserved IP addresses are never listed on public blocklists")
    return "ip", ip


def check_blacklists(target: str) -> dict[str, Any]:
    try:
        kind, value = _parse_target(target)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    zones = _zones()
    ips: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    resolved_from: str | None = None
    notes: list[str] = []
    jobs: list[tuple[Zone, str, str | None]] = []  # zone, query label, ip shown

    if kind == "ip":
        ips = [value]
    else:
        resolved_from = value
        lk = lookup_addresses(value)
        if lk.state == "error":
            notes.append(f"Could not resolve {value}: {lk.error}")
        elif lk.state == "absent":
            notes.append(f"{value} has no A/AAAA record; only domain blocklists were checked")
        for raw in lk.values[:4]:
            try:
                addr = ipaddress.ip_address(raw)
            except ValueError:
                continue
            if addr.is_global:
                ips.append(addr)
        org = organizational_domain(value)
        jobs += [(z, org, None) for z in zones if z.kind == "domain"]

    for ip in ips:
        for z in zones:
            if z.kind != "ip":
                continue
            if ip.version == 6 and not z.ipv6:
                continue
            jobs.append((z, _reverse_ip(ip), str(ip)))

    with ThreadPoolExecutor(max_workers=min(16, len(jobs) or 1)) as pool:
        verdicts = list(pool.map(lambda j: _query_zone(j[0], j[1]), jobs))

    multi_ip = len(ips) > 1
    results: list[dict[str, Any]] = []
    listed: list[dict[str, Any]] = []
    clean: list[str] = []
    unknown: list[str] = []
    for (zone, _label, ip), (state, meaning) in zip(jobs, verdicts):
        label = f"{zone.name} ({ip})" if (multi_ip and ip) else zone.name
        results.append({"zone": zone.name, "ip": ip, "type": zone.kind, "state": state, "detail": meaning})
        if state == "listed":
            listed.append({"zone": label, "codes": meaning or "Listed", "meaning": meaning, "ip": ip})
        elif state == "clean":
            clean.append(label)
        else:
            unknown.append(label)

    checks = len(results)
    if listed:
        summary = f"Listed on {len(listed)} of {checks} blocklist checks"
    elif checks and not unknown:
        summary = f"Not listed on any of the {checks} blocklists checked"
    elif checks and len(unknown) < checks:
        summary = (
            f"Not listed on the {len(clean)} blocklists that answered; "
            f"{len(unknown)} could not be checked"
        )
    else:
        summary = "Blacklist check inconclusive — no blocklist could be queried"

    return {
        "ok": True,
        "target": (target or "").strip(),
        "ip": str(ips[0]) if ips else None,
        "ips": [str(i) for i in ips],
        "resolved_from": resolved_from,
        "listed": listed,
        "clean": clean,
        "unknown": unknown,
        "results": results,
        "listed_count": len(listed),
        "complete": not unknown and checks > 0,
        "summary": summary,
        "notes": notes,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }
