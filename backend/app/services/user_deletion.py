"""Hard-delete a user while retaining an analytics-safe archive row."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import (
    AccountEvent,
    EmailVerificationToken,
    EnterpriseInquiry,
    PasswordResetToken,
    AddressRule,
    ApiKey,
    AuthSession,
    BulkJob,
    CreditLedger,
    CreditWallet,
    DeletedUser,
    DeliveryResult,
    User,
    Verification,
)


def _day_key(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d")


def _delete_user_files(user_id: int) -> None:
    import shutil

    from app.config import RESULTS_DIR, UPLOAD_DIR

    for base in (UPLOAD_DIR, RESULTS_DIR):
        shutil.rmtree(base / f"user_{user_id}", ignore_errors=True)


def archive_and_delete_user(
    db: Session,
    *,
    user: User,
    admin: User,
    reason: str | None = None,
) -> DeletedUser:
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="Cannot delete your own admin account")

    if user.role == "admin":
        other_admins = (
            db.query(func.count(User.id))
            .filter(User.role == "admin", User.id != user.id, User.is_active.is_(True))
            .scalar()
            or 0
        )
        if other_admins < 1:
            raise HTTPException(
                status_code=400,
                detail="Cannot delete the last active admin account",
            )

    verification_count = (
        db.query(func.count(Verification.id)).filter(Verification.user_id == user.id).scalar() or 0
    )
    bulk_job_count = (
        db.query(func.count(BulkJob.id)).filter(BulkJob.user_id == user.id).scalar() or 0
    )

    spent = (
        db.query(func.coalesce(func.sum(-CreditLedger.delta), 0))
        .filter(CreditLedger.user_id == user.id, CreditLedger.delta < 0)
        .scalar()
        or 0
    )
    granted = (
        db.query(func.coalesce(func.sum(CreditLedger.delta), 0))
        .filter(CreditLedger.user_id == user.id, CreditLedger.delta > 0)
        .scalar()
        or 0
    )
    refunded = (
        db.query(func.coalesce(func.sum(CreditLedger.delta), 0))
        .filter(
            CreditLedger.user_id == user.id,
            CreditLedger.service_key == "refund_unknown",
            CreditLedger.delta > 0,
        )
        .scalar()
        or 0
    )
    wallet = db.query(CreditWallet).filter(CreditWallet.user_id == user.id).first()
    balance = int(wallet.balance) if wallet else 0

    status_rows = (
        db.query(Verification.status, func.count(Verification.id))
        .filter(Verification.user_id == user.id)
        .group_by(Verification.status)
        .all()
    )
    status_distribution = {str(status): int(count) for status, count in status_rows}

    activity_by_day: dict[str, dict[str, int]] = defaultdict(
        lambda: {"valid": 0, "invalid": 0, "risky": 0, "unknown": 0, "total": 0}
    )
    for row in db.query(Verification).filter(Verification.user_id == user.id).all():
        day = _day_key(row.created_at)
        activity_by_day[day][row.status] = activity_by_day[day].get(row.status, 0) + 1
        activity_by_day[day]["total"] += 1

    credits_by_day: dict[str, dict[str, int]] = defaultdict(lambda: {"spent": 0, "granted": 0})
    for row in db.query(CreditLedger).filter(CreditLedger.user_id == user.id).all():
        day = _day_key(row.created_at)
        if row.delta < 0:
            credits_by_day[day]["spent"] += -row.delta
        elif row.delta > 0:
            credits_by_day[day]["granted"] += row.delta

    service_rows = (
        db.query(CreditLedger.service_key, func.count(CreditLedger.id), func.sum(-CreditLedger.delta))
        .filter(
            CreditLedger.user_id == user.id,
            CreditLedger.delta < 0,
            CreditLedger.service_key.isnot(None),
        )
        .group_by(CreditLedger.service_key)
        .all()
    )
    top_services = [
        {
            "service": key or "unknown",
            "count": int(count),
            "credits": int(credits or 0),
        }
        for key, count, credits in service_rows
    ]

    metrics = {
        "status_distribution": status_distribution,
        "activity_by_day": dict(activity_by_day),
        "credits_by_day": dict(credits_by_day),
        "top_services": top_services,
        "plan": user.plan or "free",
    }

    archive = DeletedUser(
        former_user_id=user.id,
        email=user.email,
        username=getattr(user, "username", "") or "",
        full_name=user.full_name or "",
        role=user.role,
        plan=user.plan or "free",
        account_created_at=user.created_at,
        deleted_at=datetime.now(timezone.utc),
        deleted_by_admin_id=admin.id,
        deleted_by_admin_email=admin.email,
        reason=(reason or "").strip() or None,
        verification_count=int(verification_count),
        bulk_job_count=int(bulk_job_count),
        credits_spent=int(spent),
        credits_granted=int(granted),
        credits_refunded=int(refunded),
        balance_at_deletion=balance,
        metrics_json=json.dumps(metrics),
    )
    try:
        db.add(archive)
        db.flush()

        # Explicit cleanup so SQLite (FK often off) still removes the full footprint
        db.query(Verification).filter(Verification.user_id == user.id).delete(
            synchronize_session=False
        )
        db.query(BulkJob).filter(BulkJob.user_id == user.id).delete(synchronize_session=False)
        db.query(CreditLedger).filter(CreditLedger.user_id == user.id).delete(
            synchronize_session=False
        )
        db.query(CreditWallet).filter(CreditWallet.user_id == user.id).delete(
            synchronize_session=False
        )
        db.query(AuthSession).filter(AuthSession.user_id == user.id).delete(
            synchronize_session=False
        )
        db.query(ApiKey).filter(ApiKey.user_id == user.id).delete(synchronize_session=False)
        db.query(AddressRule).filter(AddressRule.user_id == user.id).delete(
            synchronize_session=False
        )
        db.query(DeliveryResult).filter(DeliveryResult.user_id == user.id).delete(
            synchronize_session=False
        )
        db.query(PasswordResetToken).filter(PasswordResetToken.user_id == user.id).delete(
            synchronize_session=False
        )
        db.query(EmailVerificationToken).filter(
            EmailVerificationToken.user_id == user.id
        ).delete(synchronize_session=False)
        db.query(EnterpriseInquiry).filter(EnterpriseInquiry.user_id == user.id).delete(
            synchronize_session=False
        )
        db.query(AccountEvent).filter(AccountEvent.user_id == user.id).delete(
            synchronize_session=False
        )
        user_id = user.id
        db.delete(user)
        db.commit()
        # Uploaded lists and result files are personal data too
        _delete_user_files(user_id)
        db.refresh(archive)
        return archive
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Failed to delete user: {exc}",
        ) from exc


def deleted_user_to_public(row: DeletedUser) -> dict:
    metrics: dict = {}
    if row.metrics_json:
        try:
            metrics = json.loads(row.metrics_json)
        except json.JSONDecodeError:
            metrics = {}
    return {
        "id": row.id,
        "former_user_id": row.former_user_id,
        "email": row.email,
        "username": row.username,
        "full_name": row.full_name,
        "role": row.role,
        "plan": row.plan,
        "account_created_at": row.account_created_at,
        "deleted_at": row.deleted_at,
        "deleted_by_admin_email": row.deleted_by_admin_email,
        "reason": row.reason,
        "verification_count": row.verification_count,
        "bulk_job_count": row.bulk_job_count,
        "credits_spent": row.credits_spent,
        "credits_granted": row.credits_granted,
        "credits_refunded": row.credits_refunded,
        "balance_at_deletion": row.balance_at_deletion,
        "status_distribution": metrics.get("status_distribution") or {},
    }


def load_deleted_metrics(db: Session) -> list[dict]:
    rows = db.query(DeletedUser).all()
    out: list[dict] = []
    for row in rows:
        metrics: dict = {}
        if row.metrics_json:
            try:
                metrics = json.loads(row.metrics_json)
            except json.JSONDecodeError:
                metrics = {}
        out.append(
            {
                "row": row,
                "status_distribution": metrics.get("status_distribution") or {},
                "activity_by_day": metrics.get("activity_by_day") or {},
                "credits_by_day": metrics.get("credits_by_day") or {},
                "top_services": metrics.get("top_services") or [],
                "plan": metrics.get("plan") or row.plan or "free",
            }
        )
    return out
