"""Shared response builders so every endpoint returns identical payloads."""

from __future__ import annotations

from app.schemas import (
    CatchAllCheck,
    CheckStatus,
    DisposableCheck,
    MxCheck,
    RoleBasedCheck,
    SmtpCheck,
    VerificationChecks,
    VerificationGate,
    VerifyResponse,
)
from app.services.validator import ValidationResult


def verify_response(result: ValidationResult) -> VerifyResponse:
    checks = result.checks
    return VerifyResponse(
        email=result.email,
        normalized_email=result.normalized_email,
        status=result.status,  # type: ignore[arg-type]
        sub_status=result.sub_status,
        score=result.score,
        risk=result.risk,  # type: ignore[arg-type]
        send_recommendation=result.send_recommendation,  # type: ignore[arg-type]
        confidence=result.confidence,  # type: ignore[arg-type]
        catch_all_score=result.catch_all_score,
        free_email=result.free_email,
        did_you_mean=result.did_you_mean,
        account=result.account,
        domain=result.domain,
        domain_age_days=result.domain_age_days,
        smtp_provider=result.smtp_provider,
        mx_found=result.mx_found,
        mx_record=result.mx_record,
        firstname=result.firstname,
        lastname=result.lastname,
        checks=VerificationChecks(
            syntax=CheckStatus(**checks["syntax"]),
            domain=CheckStatus(**checks["domain"]),
            mx=MxCheck(**checks["mx"]),
            disposable=DisposableCheck(**checks["disposable"]),
            role_based=RoleBasedCheck(**checks["role_based"]),
            smtp=SmtpCheck(**checks["smtp"]),
            catch_all=CatchAllCheck(**checks["catch_all"]),
        ),
        score_reasons=result.score_reasons,
        verification_gates=[VerificationGate(**g) for g in result.verification_gates],
        verified_at=result.verified_at,
    )
