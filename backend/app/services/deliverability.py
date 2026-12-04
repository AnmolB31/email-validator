"""Local deliverability helpers: auth DNS, blacklist, email pattern finder.

All checks are best-effort with short timeouts. No paid APIs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import dns.exception
import dns.resolver

from app.config import get_settings
from app.services.validator import validate_email_address

DNSBL_ZONES = (
    "zen.spamhaus.org",
    "bl.spamcop.net",
    "b.barracudacentral.org",
    "dnsbl.sorbs.net",
)

DKIM_SELECTORS = ("default", "google", "selector1", "selector2", "k1", "s1", "mail")


def _resolver() -> dns.resolver.Resolver:
    settings = get_settings()
    r = dns.resolver.Resolver()
    r.lifetime = settings.dns_timeout_seconds
    r.timeout = settings.dns_timeout_seconds
    return r


def _safe_txt(name: str) -> list[str]:
    try:
        answers = _resolver().resolve(name, "TXT")
        records: list[str] = []
        for rdata in answers:
            parts = [p.decode() if isinstance(p, bytes) else str(p) for p in rdata.strings]
            records.append("".join(parts))
        return records
    except Exception:  # noqa: BLE001
        return []


def _safe_mx(domain: str) -> list[dict[str, Any]]:
    try:
        answers = _resolver().resolve(domain, "MX")
        hosts = []
        for rdata in answers:
            host = str(rdata.exchange).rstrip(".").lower()
            if host:
                hosts.append({"host": host, "preference": int(rdata.preference)})
        return sorted(hosts, key=lambda h: h["preference"])
    except Exception:  # noqa: BLE001
        return []


def _safe_a(domain: str) -> list[str]:
    try:
        answers = _resolver().resolve(domain, "A")
        return [str(r) for r in answers]
    except Exception:  # noqa: BLE001
        return []


def check_email_auth(domain: str) -> dict[str, Any]:
    domain = domain.strip().lower().lstrip("@")
    if not domain or not re.match(r"^[a-z0-9.-]+\.[a-z]{2,}$", domain):
        return {"ok": False, "error": "Enter a valid domain (e.g. example.com)"}

    mx = _safe_mx(domain)
    spf_records = [t for t in _safe_txt(domain) if t.lower().startswith("v=spf1")]
    dmarc_records = [t for t in _safe_txt(f"_dmarc.{domain}") if "v=dmarc1" in t.lower()]

    dkim_found: list[dict[str, str]] = []
    for selector in DKIM_SELECTORS:
        records = _safe_txt(f"{selector}._domainkey.{domain}")
        for rec in records:
            if "v=dkim1" in rec.lower() or "p=" in rec.lower():
                dkim_found.append({"selector": selector, "record": rec[:180]})
                break

    spf_ok = len(spf_records) > 0
    dmarc_ok = len(dmarc_records) > 0
    dkim_ok = len(dkim_found) > 0
    mx_ok = len(mx) > 0

    score = 0
    score += 25 if mx_ok else 0
    score += 25 if spf_ok else 0
    score += 25 if dkim_ok else 0
    score += 25 if dmarc_ok else 0

    issues: list[str] = []
    if not mx_ok:
        issues.append("No MX records found")
    if not spf_ok:
        issues.append("SPF record missing")
    if not dkim_ok:
        issues.append("No common DKIM selectors found (default/google/selector1/...)")
    if not dmarc_ok:
        issues.append("DMARC record missing at _dmarc." + domain)

    return {
        "ok": True,
        "domain": domain,
        "score": score,
        "grade": "A" if score == 100 else "B" if score >= 75 else "C" if score >= 50 else "D",
        "mx": {"ok": mx_ok, "hosts": mx},
        "spf": {"ok": spf_ok, "records": spf_records},
        "dkim": {"ok": dkim_ok, "selectors": dkim_found},
        "dmarc": {"ok": dmarc_ok, "records": dmarc_records, "policy": _parse_dmarc_policy(dmarc_records)},
        "issues": issues,
    }


def _parse_dmarc_policy(records: list[str]) -> dict[str, Any]:
    if not records:
        return {"p": None, "rua": None, "pct": None, "raw": None}
    raw = records[0]
    parts = {}
    for chunk in raw.split(";"):
        chunk = chunk.strip()
        if "=" in chunk:
            k, v = chunk.split("=", 1)
            parts[k.strip().lower()] = v.strip()
    return {
        "p": parts.get("p"),
        "sp": parts.get("sp"),
        "rua": parts.get("rua"),
        "ruf": parts.get("ruf"),
        "pct": parts.get("pct"),
        "adkim": parts.get("adkim"),
        "aspf": parts.get("aspf"),
        "raw": raw,
    }


def check_dmarc(domain: str) -> dict[str, Any]:
    result = check_email_auth(domain)
    if not result.get("ok"):
        return result
    policy = result["dmarc"]["policy"]
    recommendations: list[str] = []
    if not result["dmarc"]["ok"]:
        recommendations.append("Publish a DMARC TXT record at _dmarc." + domain)
        recommendations.append('Start with v=DMARC1; p=none; rua=mailto:dmarc@' + domain)
    else:
        p = (policy.get("p") or "").lower()
        if p == "none":
            recommendations.append("Policy is monitor-only (p=none). Move to quarantine/reject after reviewing reports.")
        elif p == "quarantine":
            recommendations.append("Good progress — consider p=reject when confident.")
        elif p == "reject":
            recommendations.append("Strong policy (p=reject). Keep monitoring aggregate reports.")
        if not policy.get("rua"):
            recommendations.append("Add rua= to receive aggregate DMARC reports.")
    return {
        "ok": True,
        "domain": domain.strip().lower().lstrip("@"),
        "present": result["dmarc"]["ok"],
        "policy": policy,
        "records": result["dmarc"]["records"],
        "recommendations": recommendations,
    }


def check_blacklists(target: str) -> dict[str, Any]:
    target = target.strip().lower()
    if not target:
        return {"ok": False, "error": "Enter a domain or IPv4 address"}

    ip = target
    resolved_from: str | None = None
    if not re.match(r"^\d{1,3}(\.\d{1,3}){3}$", target):
        domain = target.lstrip("@")
        ips = _safe_a(domain)
        if not ips:
            return {
                "ok": True,
                "target": target,
                "ip": None,
                "listed": [],
                "clean": [],
                "unknown": list(DNSBL_ZONES),
                "summary": "Could not resolve domain A record — blacklist check inconclusive",
                "listed_count": 0,
            }
        ip = ips[0]
        resolved_from = domain

    octets = ip.split(".")
    if len(octets) != 4:
        return {"ok": False, "error": "Only IPv4 blacklist checks are supported in this POC"}
    reversed_ip = ".".join(reversed(octets))

    listed: list[dict[str, str]] = []
    clean: list[str] = []
    unknown: list[str] = []

    for zone in DNSBL_ZONES:
        query = f"{reversed_ip}.{zone}"
        try:
            answers = _resolver().resolve(query, "A")
            codes = [str(a) for a in answers]
            listed.append({"zone": zone, "codes": ", ".join(codes)})
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
            clean.append(zone)
        except Exception:  # noqa: BLE001
            unknown.append(zone)

    return {
        "ok": True,
        "target": target,
        "ip": ip,
        "resolved_from": resolved_from,
        "listed": listed,
        "clean": clean,
        "unknown": unknown,
        "listed_count": len(listed),
        "summary": (
            f"Listed on {len(listed)} DNSBL(s)"
            if listed
            else "Not listed on checked DNSBLs (best-effort POC)"
        ),
    }


def find_email_candidates(first_name: str, last_name: str, domain: str) -> dict[str, Any]:
    first = re.sub(r"[^a-z]", "", first_name.strip().lower())
    last = re.sub(r"[^a-z]", "", last_name.strip().lower())
    domain = domain.strip().lower().lstrip("@")

    if not first or not last or not domain:
        return {"ok": False, "error": "First name, last name, and domain are required"}
    if not re.match(r"^[a-z0-9.-]+\.[a-z]{2,}$", domain):
        return {"ok": False, "error": "Enter a valid domain"}

    fi = first[0]
    li = last[0]
    patterns = [
        (f"{first}.{last}@{domain}", "first.last"),
        (f"{first}{last}@{domain}", "firstlast"),
        (f"{fi}{last}@{domain}", "flast"),
        (f"{first}{li}@{domain}", "firstl"),
        (f"{first}_{last}@{domain}", "first_last"),
        (f"{first}-{last}@{domain}", "first-last"),
        (f"{fi}.{last}@{domain}", "f.last"),
        (f"{first}@{domain}", "first"),
    ]

    # Deduplicate while preserving order
    seen: set[str] = set()
    unique_patterns: list[tuple[str, str]] = []
    for email, label in patterns:
        if email not in seen:
            seen.add(email)
            unique_patterns.append((email, label))

    candidates = []
    for email, label in unique_patterns[:8]:
        result = validate_email_address(email)
        candidates.append(
            {
                "email": email,
                "pattern": label,
                "status": result.status,
                "score": result.score,
                "risk": result.risk,
                "syntax_valid": result.syntax_valid,
                "domain_valid": result.domain_valid,
                "mx_valid": result.mx_valid,
                "smtp_status": result.smtp_status,
                "reason": result.reason,
            }
        )

    candidates.sort(key=lambda c: c["score"], reverse=True)
    return {
        "ok": True,
        "domain": domain,
        "query": {"first_name": first_name.strip(), "last_name": last_name.strip()},
        "candidates": candidates,
        "note": (
            "Candidates are generated from common corporate patterns and scored with the "
            "local validation engine. This does not guarantee the person uses that address."
        ),
    }


@dataclass
class ActivitySnapshot:
    email: str
    activity_score: int
    band: str
    signals: list[str] = field(default_factory=list)


_FREE_MAIL = {
    "gmail.com",
    "googlemail.com",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "yahoo.com",
    "ymail.com",
    "icloud.com",
    "me.com",
    "aol.com",
    "proton.me",
    "protonmail.com",
}


def estimate_activity_from_validation(email: str) -> dict[str, Any]:
    """Engagement-likelihood score from mailbox quality signals (local POC).

    This is not ESP open/click telemetry. It estimates how likely an address
    is to remain usable / responsive based on validation + mailbox traits.
    """
    result = validate_email_address(email)
    signals: list[str] = []
    score = 35
    method = "mailbox_quality_heuristic"

    if result.syntax_valid:
        score += 8
        signals.append("Valid address syntax")
    else:
        score -= 40
        signals.append("Invalid syntax — mailbox unlikely to engage")

    if result.domain_valid and result.mx_valid:
        score += 18
        signals.append("Domain accepts mail (MX present)")
    elif result.domain_valid:
        score -= 10
        signals.append("Domain exists but MX is weak/missing")
    else:
        score -= 25
        signals.append("Domain does not look mail-capable")

    if not result.disposable:
        score += 12
        signals.append("Not a disposable / throwaway domain")
    else:
        score -= 30
        signals.append("Disposable domain — short-lived engagement expected")

    if result.role_based:
        score -= 8
        signals.append("Role inbox (info@, sales@…) — shared / lower personal reply rate")
    else:
        score += 8
        signals.append("Personal-looking local-part — better reply potential")

    domain = (result.domain or "").lower()
    if domain in _FREE_MAIL:
        score += 6
        signals.append("Major free-mail provider — typically high open rates when valid")
    elif domain and "." in domain and not result.disposable:
        score += 10
        signals.append("Business / custom domain — stronger B2B engagement signal")

    if result.free_email and domain not in _FREE_MAIL:
        score += 2

    if result.catch_all is True:
        score -= 6
        signals.append("Catch-all domain — mailbox existence less certain")
    elif result.catch_all is False and result.smtp_status == "accepted":
        score += 4
        signals.append("Non catch-all + accepted — stronger mailbox confidence")

    if result.smtp_status == "accepted":
        score += 14
        signals.append("SMTP accepted — mailbox responds as deliverable")
    elif result.smtp_status == "rejected" and result.status == "invalid":
        score -= 35
        signals.append("SMTP rejected — very low activity expectation")
    elif result.smtp_status in {"unknown", "blocked", "timeout", "skipped"}:
        score -= 2
        signals.append("SMTP inconclusive — scored from domain/mailbox traits only")

    if result.status == "valid":
        score += 8
        signals.append("Overall validation: valid")
    elif result.status == "risky":
        score -= 5
        signals.append("Overall validation: risky")
    elif result.status == "invalid":
        score -= 20
        signals.append("Overall validation: invalid")
    else:
        signals.append("Overall validation: unknown")

    # Soft boost from validation quality score
    try:
        vscore = float(result.score or 0)
        score += int((vscore - 50) / 10)
    except (TypeError, ValueError):
        pass

    score = max(0, min(100, score))
    band = "high" if score >= 75 else "medium" if score >= 45 else "low"
    recommendation = (
        "Prioritize for outreach — strong engagement likelihood."
        if band == "high"
        else (
            "Use with caution — moderate engagement likelihood."
            if band == "medium"
            else "Deprioritize — low engagement likelihood from mailbox signals."
        )
    )

    return {
        "ok": True,
        "email": result.email,
        "activity_score": score,
        "band": band,
        "signals": signals,
        "recommendation": recommendation,
        "method": method,
        "validation_status": result.status,
        "validation_score": result.score,
        "disclaimer": (
            "Engagement likelihood from mailbox-quality signals (syntax, MX, disposable, "
            "role, provider, SMTP). Live opens/clicks/replies need an ESP connection — "
            "optional for production, not required for this demo."
        ),
    }
