from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.services.catchall_check import CatchAllResult, check_catch_all
from app.services.disposable_check import disposable_mx_provider, is_disposable_domain
from app.services.dns_check import DnsResult, check_dns_mx, is_definite_dns
from app.services.enrichment import build_enrichment
from app.services.role_check import check_role_based, toxic_kind
from app.services.scoring import compute_score
from app.services.smtp_check import SmtpResult, probe_mailbox
from app.services.syntax_check import SyntaxResult, check_syntax


@dataclass
class ValidationResult:
    email: str
    normalized_email: str | None
    status: str
    score: float
    risk: str
    checks: dict[str, Any]
    score_reasons: list[str]
    verified_at: datetime
    syntax_valid: bool
    domain_valid: bool
    mx_valid: bool
    disposable: bool
    role_based: bool
    smtp_status: str
    catch_all: bool | None
    reason: str | None
    smtp_confident: bool = False
    send_recommendation: str = "caution"
    sub_status: str | None = None
    free_email: bool = False
    did_you_mean: str | None = None
    account: str | None = None
    domain: str | None = None
    domain_age_days: int | None = None
    smtp_provider: str | None = None
    mx_found: bool = False
    mx_record: str | None = None
    firstname: str | None = None
    lastname: str | None = None
    verification_gates: list[dict[str, Any]] = field(default_factory=list)
    confidence: str = "low"  # high | medium | low
    # 1-10 likelihood that a catch-all address reaches a real person (heuristic)
    catch_all_score: int | None = None


def _empty_enrichment() -> dict[str, Any]:
    return {
        "sub_status": "failed_syntax_check",
        "free_email": False,
        "did_you_mean": None,
        "account": None,
        "domain": None,
        "domain_age_days": None,
        "smtp_provider": None,
        "mx_found": False,
        "mx_record": None,
        "firstname": None,
        "lastname": None,
    }


def _build_gates(
    *,
    syntax_ok: bool,
    domain_ok: bool,
    mx_ok: bool,
    disposable: bool,
    role_based: bool,
    smtp_status: str,
    smtp_confident: bool,
    smtp_reason: str | None,
    dns_ambiguous: bool,
    catch_all: bool | None,
) -> list[dict[str, Any]]:
    """Explain what industry validators typically require for a 'good' address."""
    mailbox_state = (
        "pass"
        if smtp_status == "accepted" and smtp_confident
        else "fail"
        if smtp_status == "rejected" and smtp_confident
        else "unknown"
    )
    catch_all_state = (
        "unknown" if catch_all is None else "fail" if catch_all else "pass"
    )
    domain_state = "unknown" if dns_ambiguous and not domain_ok else "pass" if domain_ok else "fail"
    mx_state = "unknown" if dns_ambiguous and not mx_ok else "pass" if mx_ok else "fail"
    return [
        {
            "id": "syntax",
            "label": "Valid email syntax",
            "required": True,
            "passed": syntax_ok,
            "state": "pass" if syntax_ok else "fail",
            "detail": "RFC-compliant local-part and domain",
        },
        {
            "id": "domain",
            "label": "Domain resolves",
            "required": True,
            "passed": domain_ok,
            "state": domain_state,
            "detail": "Domain DNS lookup was inconclusive" if domain_state == "unknown" else "Domain exists in DNS",
        },
        {
            "id": "mx",
            "label": "Mail exchange (MX) present",
            "required": True,
            "passed": mx_ok,
            "state": mx_state,
            "detail": "MX lookup was inconclusive" if mx_state == "unknown" else "Domain can receive mail",
        },
        {
            "id": "not_disposable",
            "label": "Not a disposable domain",
            "required": False,
            "passed": not disposable,
            "state": "fail" if disposable else "pass",
            "detail": "Temporary inbox providers are high risk",
        },
        {
            "id": "not_role",
            "label": "Not a role account",
            "required": False,
            "passed": not role_based,
            "state": "fail" if role_based else "pass",
            "detail": "Role inboxes (info@, support@) are often shared",
        },
        {
            "id": "not_catchall",
            "label": "Not an accept-all domain",
            "required": False,
            "passed": catch_all is not True,
            "state": catch_all_state,
            "detail": "Catch-all domains accept any local-part",
        },
        {
            "id": "mailbox",
            "label": "SMTP recipient response",
            "required": False,
            "passed": mailbox_state == "pass",
            "state": mailbox_state,
            "detail": smtp_reason
            or "An SMTP response is supporting evidence, not proof of inbox delivery",
        },
    ]


def _with_enrichment(result: ValidationResult, enrichment: dict[str, Any]) -> ValidationResult:
    result.sub_status = enrichment.get("sub_status")
    result.free_email = bool(enrichment.get("free_email"))
    result.did_you_mean = enrichment.get("did_you_mean")
    result.account = enrichment.get("account")
    result.domain = enrichment.get("domain")
    result.domain_age_days = enrichment.get("domain_age_days")
    result.smtp_provider = enrichment.get("smtp_provider")
    result.mx_found = bool(enrichment.get("mx_found"))
    result.mx_record = enrichment.get("mx_record")
    result.firstname = enrichment.get("firstname")
    result.lastname = enrichment.get("lastname")
    return result


# Why the mailbox check gave no answer (ZeroBounce-style "unknown" sub-statuses)
_CHECK_FAILED_SUB_STATUS = {
    "antispam": "antispam_system",
    "connection": "failed_smtp_connection",
    "timeout": "timeout_exceeded",
    "budget": "timeout_exceeded",
    "greylisted": "greylisted",
}

_BIG_MAIL_HOSTS = ("google", "outlook", "protection.outlook", "zoho", "pphosted", "mimecast")


def catch_all_quality_score(
    local_part: str | None,
    mx_hosts: list[dict],
    *,
    role_based: bool = False,
    disposable: bool = False,
) -> int:
    """Heuristic 1-10: how likely a catch-all address belongs to a real person.

    Name-like local parts (priya.sharma) on business mail hosts score high;
    random strings, long digit runs, role and disposable addresses score low.
    """
    import re

    local = (local_part or "").lower().split("+", 1)[0]
    score = 5
    if re.fullmatch(r"[a-z]{2,}[._-][a-z]{2,}", local):
        score += 3
    elif re.fullmatch(r"[a-z]{2,}", local) and len(local) <= 15:
        score += 1
    if re.search(r"\d{4,}", local):
        score -= 2
    if len(local) > 25 or re.search(r"[bcdfghjklmnpqrstvwxz]{6,}", local):
        score -= 2
    mx = " ".join(str(h.get("host") or "") for h in mx_hosts).lower()
    if any(k in mx for k in _BIG_MAIL_HOSTS):
        score += 1
    if role_based:
        score -= 3
    if disposable:
        score -= 4
    return max(1, min(10, score))


def validate_email_address(
    raw_email: str,
    *,
    include_domain_age: bool = True,
    dns_result: DnsResult | None = None,
    prechecked_catch_all: CatchAllResult | None = None,
    prechecked_smtp: SmtpResult | None = None,
    prechecked_syntax: SyntaxResult | None = None,
) -> ValidationResult:
    original = (raw_email or "").strip()
    verified_at = datetime.now(timezone.utc)

    syntax = prechecked_syntax or check_syntax(original)
    if not syntax.passed:
        score = compute_score(
            syntax_ok=False,
            domain_ok=False,
            mx_ok=False,
            disposable=False,
            role_based=False,
            smtp_status="skipped",
            catch_all=None,
        )
        checks = {
            "syntax": {"status": "fail", "reason": syntax.reason},
            "domain": {"status": "skipped", "reason": "Skipped due to invalid syntax"},
            "mx": {"status": "skipped", "hosts": [], "reason": "Skipped due to invalid syntax"},
            "disposable": {"value": False},
            "role_based": {"value": False, "prefix": None},
            "smtp": {
                "status": "skipped",
                "reason": "Skipped due to invalid syntax",
                "confident": False,
            },
            "catch_all": {"value": None, "reason": "Skipped due to invalid syntax"},
        }
        enrichment = _empty_enrichment()
        if "@" in original:
            maybe_local, maybe_domain = original.split("@", 1)
            enrichment["account"] = maybe_local or None
            enrichment["domain"] = maybe_domain or None
        gates = _build_gates(
            syntax_ok=False,
            domain_ok=False,
            mx_ok=False,
            disposable=False,
            role_based=False,
            smtp_status="skipped",
            smtp_confident=False,
            smtp_reason="Skipped due to invalid syntax",
            dns_ambiguous=False,
            catch_all=None,
        )
        result = ValidationResult(
            email=original,
            normalized_email=None,
            status=score.status,
            score=score.score,
            risk=score.risk,
            checks=checks,
            score_reasons=score.reasons,
            verified_at=verified_at,
            syntax_valid=False,
            domain_valid=False,
            mx_valid=False,
            disposable=False,
            role_based=False,
            smtp_status="skipped",
            catch_all=None,
            reason=syntax.reason,
            send_recommendation=score.send_recommendation,
            verification_gates=gates,
            confidence=score.confidence,
        )
        return _with_enrichment(result, enrichment)

    domain = syntax.domain or ""
    dns = dns_result or check_dns_mx(domain)
    if dns_result is None and not is_definite_dns(dns):
        dns = check_dns_mx(domain)  # one retry, as in bulk
    disposable = is_disposable_domain(domain) or disposable_mx_provider(dns.hosts) is not None
    role = check_role_based(syntax.local_part)
    toxic = toxic_kind(syntax.local_part)
    role_based = role.is_role_based or toxic is not None

    dns_ambiguous = bool(
        dns.domain_reason
        and (
            "timed out" in (dns.domain_reason or "").lower()
            or "inconclusive" in (dns.domain_reason or "").lower()
            or "failed" in (dns.domain_reason or "").lower()
            or "nameserver" in (dns.domain_reason or "").lower()
        )
        and "NXDOMAIN" not in (dns.domain_reason or "")
    )

    smtp_status = "skipped"
    smtp_reason = "SMTP check not attempted"
    smtp_confident = False
    smtp_testable = False
    smtp_kind: str | None = None
    catch_all_value: bool | None = None
    catch_all_reason = "Catch-all check not attempted"

    if dns.mx_ok and dns.hosts:
        if disposable or toxic is not None:
            # info@, sales@… are checked like any mailbox: a closed one is invalid
            smtp_reason = (
                "SMTP recipient check skipped because this address has a separate risk signal"
            )
            if prechecked_catch_all is not None:
                catch_all_value = prechecked_catch_all.value
                catch_all_reason = prechecked_catch_all.reason
            else:
                catch_all_reason = (
                    "Catch-all check skipped because this address has a separate risk signal"
                )
        elif prechecked_catch_all is not None and prechecked_catch_all.value is True:
            smtp_status = "skipped"  # every address is accepted here; probing proves nothing
            smtp_reason = (
                "Domain accepted a deliberately unlikely recipient; "
                "this does not confirm the requested mailbox exists"
            )
            catch_all_value = True
            catch_all_reason = prechecked_catch_all.reason
        else:
            smtp = prechecked_smtp or probe_mailbox(
                syntax.normalized_email or original, dns.hosts
            )
            smtp_status = smtp.status
            smtp_reason = smtp.reason
            smtp_confident = bool(smtp.confident)
            smtp_testable = bool(smtp.testable)
            smtp_kind = getattr(smtp, "kind", None)
            if prechecked_catch_all is not None:
                catch_all = prechecked_catch_all
            elif prechecked_smtp is not None:
                catch_all = CatchAllResult(
                    value=None,
                    reason="Catch-all probe not available for this domain",
                )
            else:
                catch_all = check_catch_all(domain, dns.hosts, smtp_status)
            catch_all_value = catch_all.value
            catch_all_reason = catch_all.reason
    elif not dns.domain_ok:
        smtp_status = "skipped"
        smtp_reason = "Skipped because domain/DNS check failed"
        catch_all_reason = "Skipped because domain/DNS check failed"
    else:
        smtp_status = "skipped"
        smtp_reason = "Skipped because no usable MX hosts"
        catch_all_reason = "Skipped because no usable MX hosts"

    enrichment = build_enrichment(
        local_part=syntax.local_part,
        domain=domain,
        mx_hosts=dns.hosts,
        syntax_ok=True,
        domain_ok=dns.domain_ok,
        mx_ok=dns.mx_ok,
        disposable=disposable,
        role_based=role_based,
        smtp_status=smtp_status,
        smtp_confident=smtp_confident,
        catch_all=catch_all_value,
        dns_ambiguous=dns_ambiguous,
        include_domain_age=include_domain_age,
    )

    score = compute_score(
        syntax_ok=True,
        domain_ok=dns.domain_ok,
        mx_ok=dns.mx_ok,
        disposable=disposable,
        role_based=role_based,
        smtp_status=smtp_status,
        smtp_confident=smtp_confident,
        catch_all=catch_all_value,
        dns_ambiguous=dns_ambiguous,
        smtp_testable=smtp_testable,
        possible_typo=bool(enrichment.get("did_you_mean")),
        smtp_kind=smtp_kind,
    )

    if toxic is not None:
        enrichment["sub_status"] = toxic
    elif smtp_status == "rejected" and smtp_confident and smtp_kind in {"mailbox_full", "mailbox_disabled"}:
        enrichment["sub_status"] = smtp_kind
    elif score.status == "unknown" and smtp_kind in _CHECK_FAILED_SUB_STATUS:
        enrichment["sub_status"] = _CHECK_FAILED_SUB_STATUS[smtp_kind]
    if score.status == "valid" and score.confidence == "medium" and smtp_status != "accepted":
        # Domain + MX verified, mailbox itself not probed (an accepted mailbox on a
        # domain whose catch-all test was inconclusive keeps mailbox_acceptance_unconfirmed)
        enrichment["sub_status"] = "mailbox_not_probed"

    checks = {
        "syntax": {"status": "pass", "reason": None},
        "domain": {
            "status": "unknown" if dns_ambiguous and not dns.domain_ok else "pass" if dns.domain_ok else "fail",
            "reason": dns.domain_reason,
        },
        "mx": {
            "status": "unknown" if dns_ambiguous and not dns.mx_ok else "pass" if dns.mx_ok else "fail",
            "hosts": dns.hosts,
            "reason": dns.mx_reason,
        },
        "disposable": {"value": disposable},
        "role_based": {"value": role_based, "prefix": role.prefix or (syntax.local_part if toxic else None)},
        "smtp": {
            "status": smtp_status,
            "reason": smtp_reason,
            "confident": smtp_confident,
        },
        "catch_all": {"value": catch_all_value, "reason": catch_all_reason},
        "free_email": {"value": enrichment["free_email"]},
    }

    gates = _build_gates(
        syntax_ok=True,
        domain_ok=dns.domain_ok,
        mx_ok=dns.mx_ok,
        disposable=disposable,
        role_based=role_based,
        smtp_status=smtp_status,
        smtp_confident=smtp_confident,
        smtp_reason=smtp_reason,
        dns_ambiguous=dns_ambiguous,
        catch_all=catch_all_value,
    )

    primary_reason = score.reasons[0] if score.reasons else None
    result = ValidationResult(
        email=original,
        normalized_email=syntax.normalized_email,
        status=score.status,
        score=score.score,
        risk=score.risk,
        checks=checks,
        score_reasons=score.reasons,
        verified_at=verified_at,
        syntax_valid=True,
        domain_valid=dns.domain_ok,
        mx_valid=dns.mx_ok,
        disposable=disposable,
        role_based=role_based,
        smtp_status=smtp_status,
        smtp_confident=smtp_confident,
        catch_all=catch_all_value,
        reason=primary_reason,
        send_recommendation=score.send_recommendation,
        verification_gates=gates,
        confidence=score.confidence,
        catch_all_score=(
            catch_all_quality_score(
                syntax.local_part, dns.hosts, role_based=role_based, disposable=disposable
            )
            if catch_all_value is True
            else None
        ),
    )
    return _with_enrichment(result, enrichment)
