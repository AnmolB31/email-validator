"""Deterministic, explainable scoring.

Classification (status / confidence):

* invalid  (high)   — bad syntax, domain does not exist, no MX, or the mail
                       server confidently said "mailbox unknown".
* valid    (high)   — mail server accepted this exact mailbox and the domain is
                       not catch-all.
* valid    (medium) — syntax, domain and MX verified; not disposable, not a role
                       inbox, not catch-all; the mailbox is not probed by design
                       (Gmail, Outlook, Yahoo… block or fake probes, or checks are
                       turned off). Disabled with VALID_REQUIRES_SMTP_CONFIRMATION=true.
* risky             — disposable, role-based, catch-all, or likely typo.
* unknown           — no reliable answer: a mail server answered ambiguously
                       (greylisting, unclear 5xx), DNS was inconclusive, or the
                       check failed on our side (our IP refused, port 25 blocked,
                       timeout, bulk time limit). Unknown results are refunded.
"""

from dataclasses import dataclass

UNTESTABLE_SMTP_STATUSES = {"blocked", "timeout", "skipped"}

# The mailbox check failed on our side: say why, and never call the address valid.
_PROBE_FAILED_REASONS = {
    "antispam": "Mail server refused the check (our server's IP or reputation is blocked); mailbox could not be checked (-25)",
    "timeout": "Mail server did not answer in time; mailbox could not be checked (-25)",
    "budget": "Mailbox check not run before the bulk time limit; re-verify later (-25)",
    "connection": "Could not connect to the mail server on port 25; mailbox could not be checked (-25)",
}


@dataclass
class ScoreResult:
    score: float
    status: str  # valid | invalid | risky | unknown
    risk: str  # low | medium | high | unknown
    reasons: list[str]
    send_recommendation: str = "caution"  # safe_to_send | do_not_send | caution
    confidence: str = "low"  # high | medium | low


def _strict_default() -> bool:
    from app.config import get_settings

    return bool(get_settings().valid_requires_smtp_confirmation)


def compute_score(
    *,
    syntax_ok: bool,
    domain_ok: bool,
    mx_ok: bool,
    disposable: bool,
    role_based: bool,
    smtp_status: str,
    catch_all: bool | None,
    dns_ambiguous: bool = False,
    smtp_confident: bool = False,
    smtp_testable: bool | None = None,
    possible_typo: bool = False,
    strict: bool | None = None,
    smtp_kind: str | None = None,
) -> ScoreResult:
    """``smtp_kind`` says why an untested mailbox was not tested: ``not_probed`` (by
    design) keeps a clean address valid; anything else means the check failed."""
    reasons: list[str] = []
    if strict is None:
        strict = _strict_default()

    if not syntax_ok:
        return ScoreResult(
            score=0,
            status="invalid",
            risk="high",
            reasons=["Invalid email syntax (-100)"],
            send_recommendation="do_not_send",
            confidence="high",
        )

    if not domain_ok and not dns_ambiguous:
        return ScoreResult(
            score=0,
            status="invalid",
            risk="high",
            reasons=["Domain/DNS check failed (-100)"],
            send_recommendation="do_not_send",
            confidence="high",
        )

    # A server that never gave an opinion about the mailbox
    if smtp_testable is None:
        smtp_testable = smtp_status not in UNTESTABLE_SMTP_STATUSES
    untestable = smtp_status in UNTESTABLE_SMTP_STATUSES or (
        smtp_status == "unknown" and not smtp_testable
    )
    # Skipped without a failure reason = skipped on purpose (disposable, role, …)
    not_probed = untestable and (
        smtp_kind == "not_probed" or (smtp_kind is None and smtp_status == "skipped")
    )
    probe_failed = untestable and not not_probed

    score = 100.0

    if dns_ambiguous and not domain_ok:
        score -= 25
        reasons.append("DNS lookup inconclusive (-25)")

    if not mx_ok:
        if dns_ambiguous:
            score -= 20
            reasons.append("MX records could not be confirmed (-20)")
        else:
            score -= 50
            reasons.append("No usable MX records (-50)")

    if disposable:
        score -= 35
        reasons.append("Disposable/temporary email domain (-35)")

    if role_based:
        score -= 10
        reasons.append("Role-based address prefix (-10)")

    if possible_typo:
        score -= 30
        reasons.append("Domain looks like a typo of a common provider (-30)")

    confident_reject = smtp_status == "rejected" and smtp_confident

    if confident_reject:
        score -= 45
        reasons.append(
            {
                "mailbox_full": "Mail server says the mailbox is full and cannot receive mail (-45)",
                "mailbox_disabled": "Mail server says the mailbox is disabled (-45)",
            }.get(smtp_kind or "", "Mail server says this mailbox does not exist (-45)")
        )
    elif smtp_status == "rejected":
        score -= 25
        reasons.append("SMTP rejection was ambiguous; mailbox existence could not be confirmed (-25)")
    elif smtp_status == "accepted":
        if smtp_confident:
            reasons.append("SMTP server accepted recipient (+supporting signal, no penalty)")
        else:
            score -= 25
            reasons.append("SMTP acceptance was not a confident signal (-25)")
    elif not_probed:
        score -= 10
        if smtp_status == "skipped":
            reasons.append("Mailbox probe skipped; result based on syntax/DNS/MX (-10)")
        else:
            reasons.append(
                "Provider does not allow mailbox probing; result based on syntax/DNS/MX (-10)"
            )
    elif probe_failed:
        score -= 25
        reasons.append(_PROBE_FAILED_REASONS.get(smtp_kind or smtp_status, _PROBE_FAILED_REASONS["connection"]))
    else:
        score -= 25
        reasons.append(
            "SMTP response was inconclusive; mailbox existence could not be confirmed (-25)"
        )

    if catch_all is True:
        score -= 20
        reasons.append("Possible catch-all domain (-20)")
    elif catch_all is False:
        reasons.append("Domain does not appear to be catch-all (no penalty)")
    elif smtp_status == "accepted":
        score -= 10
        reasons.append("Catch-all status could not be confirmed (-10)")

    score = max(0.0, min(100.0, score))

    hard_mx_failure = not mx_ok and not dns_ambiguous
    mailbox_confirmed = smtp_status == "accepted" and smtp_confident and catch_all is False
    # Accepted but catch-all unknown, or provider/network did not allow a probe
    likely_deliverable = (
        not strict
        and mx_ok
        and domain_ok
        and catch_all is not True
        and (not_probed or (smtp_status == "accepted" and smtp_confident))
    )
    additional_risk = disposable or role_based or catch_all is True or possible_typo

    confidence = "low"
    if confident_reject or hard_mx_failure:
        status, risk, confidence = "invalid", "high", "high"
    elif dns_ambiguous and not domain_ok:
        status, risk = "unknown", "unknown"
    elif additional_risk:
        status = "risky"
        risk = "medium" if score >= 50 else "high"
        confidence = "medium"
    elif mailbox_confirmed and score >= 80:
        status, risk, confidence = "valid", "low", "high"
    elif likely_deliverable and score >= 80:
        status, risk, confidence = "valid", "low", "medium"
    elif mailbox_confirmed or likely_deliverable:
        status = "risky"
        risk = "medium" if score >= 50 else "high"
        confidence = "medium"
    else:
        status, risk = "unknown", "unknown"

    if status == "valid":
        send_recommendation = "safe_to_send"
    elif status == "invalid":
        send_recommendation = "do_not_send"
    else:
        send_recommendation = "caution"

    return ScoreResult(
        score=round(score, 1),
        status=status,
        risk=risk,
        reasons=reasons,
        send_recommendation=send_recommendation,
        confidence=confidence,
    )
