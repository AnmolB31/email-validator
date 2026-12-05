"""Deliverability services: email finder and mailbox-activity heuristic.

Auth DNS checks (SPF/DKIM/DMARC/MX) live in ``dns_auth`` and blocklist checks
in ``dnsbl``; both are re-exported here.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from app.config import get_settings
from app.services.validator import validate_email_address

# Auth DNS and blocklist checks live in dedicated modules; re-exported here
# so existing imports keep working.
from app.services.dns_auth import (  # noqa: E402
    check_dmarc,
    check_email_auth,
    normalize_domain,
)
from app.services.dnsbl import check_blacklists  # noqa: E402

# Most common corporate address patterns, most likely first (used to rank
# candidates the mail server cannot tell apart, e.g. on catch-all domains).
FINDER_PATTERNS: tuple[tuple[str, str], ...] = (
    ("{first}.{last}", "first.last"),
    ("{first}", "first"),
    ("{f}{last}", "flast"),
    ("{first}{last}", "firstlast"),
    ("{first}{l}", "firstl"),
    ("{f}.{last}", "f.last"),
    ("{first}_{last}", "first_last"),
    ("{first}-{last}", "first-last"),
    ("{last}.{first}", "last.first"),
    ("{last}", "last"),
)

_STATUS_RANK = {"valid": 0, "risky": 1, "unknown": 2, "invalid": 3}
_CONFIDENCE_RANK = {"high": 0, "medium": 1, "low": 2}


def _ascii_name(value: str) -> str:
    """José-María → josemaria (transliterate instead of dropping letters)."""
    decomposed = unicodedata.normalize("NFKD", value or "")
    ascii_only = decomposed.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z]", "", ascii_only)


def _validate_candidates(emails: list[str]) -> list[Any]:
    """Validate all candidates in one SMTP session per domain (one catch-all probe)."""
    from app.services.bulk_engine import BulkEngine

    settings = get_settings()
    engine = BulkEngine(settings=settings.model_copy(update={"bulk_smtp_time_budget_seconds": 20}))
    results: list[Any] = [None] * len(emails)
    for batch in engine.run(emails):
        for idx, result in batch:
            results[idx] = result
    return results


def find_email_candidates(first_name: str, last_name: str, domain: str) -> dict[str, Any]:
    first = _ascii_name(first_name)
    last = _ascii_name(last_name)
    if not first or not last or not (domain or "").strip():
        return {"ok": False, "error": "First name, last name, and domain are required"}
    name = normalize_domain(domain)
    if not name:
        return {"ok": False, "error": "Enter a valid domain (e.g. acme.com)"}

    values = {"first": first, "last": last, "f": first[0], "l": last[0]}
    seen: set[str] = set()
    patterns: list[tuple[str, str, int]] = []
    for prior, (template, label) in enumerate(FINDER_PATTERNS):
        email = f"{template.format(**values)}@{name}"
        if email not in seen:
            seen.add(email)
            patterns.append((email, label, prior))

    results = _validate_candidates([p[0] for p in patterns])
    catch_all = any(getattr(r, "catch_all", None) is True for r in results if r is not None)
    candidates = []
    for (email, label, prior), result in zip(patterns, results):
        if result is None:
            continue
        smtp_status = getattr(result, "smtp_status", "unknown")
        confirmed = (
            smtp_status == "accepted"
            and bool(getattr(result, "smtp_confident", False))
            and getattr(result, "catch_all", None) is False
        )
        candidates.append(
            {
                "email": email,
                "pattern": label,
                "status": result.status,
                "confidence": getattr(result, "confidence", "low"),
                "confirmed": confirmed,
                "score": result.score,
                "risk": result.risk,
                "syntax_valid": result.syntax_valid,
                "domain_valid": result.domain_valid,
                "mx_valid": result.mx_valid,
                "smtp_status": smtp_status,
                "reason": result.reason,
                "_prior": prior,
            }
        )

    candidates.sort(
        key=lambda c: (
            not c["confirmed"],
            _STATUS_RANK.get(c["status"], 9),
            _CONFIDENCE_RANK.get(c["confidence"], 9),
            c["_prior"],
        )
    )
    for c in candidates:
        c.pop("_prior", None)

    confirmed_count = sum(1 for c in candidates if c["confirmed"])
    if confirmed_count:
        note = (
            f"The mail server confirmed {confirmed_count} address(es). "
            "Unconfirmed candidates are ranked by how common the pattern is."
        )
    elif catch_all:
        note = (
            f"{name} accepts mail for any address (catch-all), so no candidate can be "
            "confirmed. Candidates are ranked by how common the pattern is."
        )
    elif candidates and not candidates[0]["mx_valid"]:
        note = f"{name} cannot receive email (no usable MX records)."
    else:
        note = (
            "The mail server did not confirm any address (many providers block "
            "mailbox checks). Candidates are ranked by how common the pattern is."
        )
    return {
        "ok": True,
        "domain": name,
        "query": {"first_name": first_name.strip(), "last_name": last_name.strip()},
        "catch_all": catch_all,
        "confirmed_count": confirmed_count,
        "best_guess": candidates[0]["email"] if candidates else None,
        "candidates": candidates,
        "note": note,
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
