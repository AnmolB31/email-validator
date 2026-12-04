from collections.abc import Iterable
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import Verification
from app.services.privacy import blind_index, decrypt_text, encrypt_json, encrypt_text
from app.services.validator import ValidationResult


def save_verification(
    db: Session,
    result: ValidationResult,
    *,
    bulk_job_id: str | None = None,
    user_id: int | None = None,
) -> Verification:
    row = _verification_record(
        result,
        bulk_job_id=bulk_job_id,
        user_id=user_id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def add_verifications(
    db: Session,
    results: Iterable[ValidationResult],
    *,
    bulk_job_id: str | None = None,
    user_id: int | None = None,
    compact: bool = False,
) -> int:
    rows = [
        _verification_record(
            result,
            bulk_job_id=bulk_job_id,
            user_id=user_id,
            compact=compact,
        )
        for result in results
    ]
    db.add_all(rows)
    return len(rows)


def _verification_record(
    result: ValidationResult,
    *,
    bulk_job_id: str | None,
    user_id: int | None,
    compact: bool = False,
) -> Verification:
    if compact:
        # Bulk rows: the full per-check payload is already in the result
        # file; keep the DB row small (50k rows × full payload ≈ 200 MB).
        details_payload: dict = {
            "score_reasons": result.score_reasons,
            "sub_status": result.sub_status,
            "send_recommendation": result.send_recommendation,
            "confidence": result.confidence,
            "did_you_mean": result.did_you_mean,
        }
        return _row(result, details_payload, bulk_job_id=bulk_job_id, user_id=user_id)
    details_payload = {
        "checks": result.checks,
        "score_reasons": result.score_reasons,
        "sub_status": result.sub_status,
        "send_recommendation": result.send_recommendation,
        "free_email": result.free_email,
        "did_you_mean": result.did_you_mean,
        "account": result.account,
        "domain": result.domain,
        "domain_age_days": result.domain_age_days,
        "smtp_provider": result.smtp_provider,
        "mx_found": result.mx_found,
        "mx_record": result.mx_record,
        "firstname": result.firstname,
        "lastname": result.lastname,
        "verification_gates": result.verification_gates,
        "confidence": result.confidence,
    }
    return _row(result, details_payload, bulk_job_id=bulk_job_id, user_id=user_id)


def _row(
    result: ValidationResult,
    details_payload: dict,
    *,
    bulk_job_id: str | None,
    user_id: int | None,
) -> Verification:
    row = Verification(
        user_id=user_id,
        original_email=encrypt_text(result.email) or "",
        normalized_email=encrypt_text(result.normalized_email),
        email_blind_index=blind_index(result.normalized_email or result.email),
        status=result.status,
        score=result.score,
        risk=result.risk,
        syntax_valid=result.syntax_valid,
        domain_valid=result.domain_valid,
        mx_valid=result.mx_valid,
        disposable=result.disposable,
        role_based=result.role_based,
        smtp_status=result.smtp_status,
        catch_all=result.catch_all,
        reason=encrypt_text(result.reason),
        details=encrypt_json(details_payload),
        bulk_job_id=bulk_job_id,
        created_at=result.verified_at or datetime.now(timezone.utc),
    )
    return row


def verification_to_history_item(row: Verification) -> dict:
    return {
        "id": row.id,
        "email": decrypt_text(row.original_email) or "",
        "normalized_email": decrypt_text(row.normalized_email),
        "status": row.status,
        "score": row.score,
        "risk": row.risk,
        "syntax_valid": row.syntax_valid,
        "domain_valid": row.domain_valid,
        "mx_valid": row.mx_valid,
        "disposable": row.disposable,
        "role_based": row.role_based,
        "smtp_status": row.smtp_status,
        "catch_all": row.catch_all,
        "reason": decrypt_text(row.reason),
        "created_at": row.created_at,
    }
