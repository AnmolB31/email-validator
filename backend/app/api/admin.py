import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.api import bulk
from app.config import get_settings
from app.database import check_database, database_backend_label, get_db, utc_day
from app.deps import require_admin
from app.models import (
    EnterpriseInquiry,
    AuthSession,
    BulkJob,
    CreditLedger,
    CreditWallet,
    DeletedUser,
    User,
    Verification,
)
from app.schemas import (
    AdminFreeCreditsResponse,
    AdminFreeCreditsUpdateRequest,
    AdminPriceListResponse,
    AdminPriceUpdateRequest,
    SmtpReadinessResponse,
    EnterpriseInquiryItem,
    EnterpriseInquiryListResponse,
    AdminAnalyticsInsight,
    AdminAnalyticsResponse,
    AdminRevenue,
    AdminAssignPlanRequest,
    AdminCreditGrantRequest,
    AdminCreditGrantResponse,
    AdminCreditPackGrantRequest,
    AdminDeleteUserResponse,
    AdminOverviewResponse,
    AdminQueryResponse,
    AdminQueryUserResult,
    AdminServiceGrantsRequest,
    AdminServiceGrantsResponse,
    AdminSessionItem,
    AdminSessionsResponse,
    AdminUpdateUserRequest,
    AdminUploadItem,
    AdminUploadsResponse,
    CreditLedgerItem,
    DeletedUserPublic,
    DeletedUsersListResponse,
    ServiceCatalogItem,
    UserPublic,
    UsersListResponse,
)
from app.services.geoip import locate
from app.services.account_validation import assert_unique_username
from app.services.email_verification import mark_verified
from app.services.credits import (
    ANNUAL_MONTHS_CHARGED,
    PAID_PLAN_IDS,
    PRICE_CACHE_SECONDS,
    admin_price_list,
    set_prices,
    assign_plan,
    billing_label,
    credit,
    free_credits_customized,
    free_monthly_credits,
    get_or_create_wallet,
    set_free_monthly_credits,
    grant_pack,
)
from app.services import mfa as mfa_service
from app.services.security import hash_password
from app.services.service_access import SERVICE_CATALOG, get_user_grants, set_user_grants
from app.services.revenue import revenue_metrics
from app.services.smtp_readiness import smtp_readiness
from app.services.user_deletion import (
    archive_and_delete_user,
    deleted_user_to_public,
    load_deleted_metrics,
)
from app.services.users_public import user_to_public

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.get("/overview", response_model=AdminOverviewResponse)
def admin_overview(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminOverviewResponse:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    total_users = db.query(func.count(User.id)).scalar() or 0
    active_users = db.query(func.count(User.id)).filter(User.is_active.is_(True)).scalar() or 0
    admin_users = db.query(func.count(User.id)).filter(User.role == "admin").scalar() or 0
    disabled_users = total_users - active_users
    active_sessions = (
        db.query(func.count(AuthSession.id))
        .filter(AuthSession.revoked_at.is_(None), AuthSession.expires_at > now)
        .scalar()
        or 0
    )
    total_verifications = db.query(func.count(Verification.id)).scalar() or 0
    total_bulk_jobs = db.query(func.count(BulkJob.id)).scalar() or 0
    db_probe = check_database()

    return AdminOverviewResponse(
        total_users=total_users,
        active_users=active_users,
        admin_users=admin_users,
        disabled_users=disabled_users,
        active_sessions=active_sessions,
        total_verifications=total_verifications,
        total_bulk_jobs=total_bulk_jobs,
        privacy_admin_can_view_all=settings.privacy_admin_can_view_all,
        database=database_backend_label() if db_probe.get("ok") else "unavailable",
        app_version=settings.app_version,
        environment=settings.app_env,
    )


@router.get("/smtp-readiness", response_model=SmtpReadinessResponse)
def smtp_readiness_check(_: User = Depends(require_admin)) -> SmtpReadinessResponse:
    """Live test: can this server get mailbox-level answers (port 25, DNS names, IP reputation)?"""
    return SmtpReadinessResponse(**smtp_readiness())


def _price_list() -> AdminPriceListResponse:
    return AdminPriceListResponse(
        items=admin_price_list(),
        annual_months_charged=ANNUAL_MONTHS_CHARGED,
        cache_seconds=PRICE_CACHE_SECONDS,
    )


@router.get("/pricing", response_model=AdminPriceListResponse)
def get_pricing(_: User = Depends(require_admin)) -> AdminPriceListResponse:
    """Plan and pack prices, each with its built-in default."""
    return _price_list()


@router.put("/pricing", response_model=AdminPriceListResponse)
def put_pricing(
    payload: AdminPriceUpdateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminPriceListResponse:
    """Change plan (monthly) and pack prices; null goes back to the default price."""
    set_prices(db, admin, payload.prices)
    return _price_list()


def _free_credits() -> AdminFreeCreditsResponse:
    return AdminFreeCreditsResponse(
        credits=free_monthly_credits(),
        default_credits=get_settings().plan_free_credits,
        customized=free_credits_customized(),
        cache_seconds=PRICE_CACHE_SECONDS,
    )


@router.get("/free-credits", response_model=AdminFreeCreditsResponse)
def get_free_credits(_: User = Depends(require_admin)) -> AdminFreeCreditsResponse:
    """Credits every account gets on sign-up and each month on the Free plan."""
    return _free_credits()


@router.put("/free-credits", response_model=AdminFreeCreditsResponse)
def put_free_credits(
    payload: AdminFreeCreditsUpdateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminFreeCreditsResponse:
    """New sign-ups get the new amount at once; existing Free accounts are topped up
    to it on the 1st of the month. Credits already in wallets are never taken away."""
    set_free_monthly_credits(db, admin, payload.credits)
    return _free_credits()


@router.get("/sessions", response_model=AdminSessionsResponse)
def list_sessions(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    active_only: bool = Query(True),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminSessionsResponse:
    now = datetime.now(timezone.utc)
    query = db.query(AuthSession, User).join(User, User.id == AuthSession.user_id)
    if active_only:
        query = query.filter(AuthSession.revoked_at.is_(None), AuthSession.expires_at > now)

    total = query.count()
    rows = (
        query.order_by(AuthSession.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    items: list[AdminSessionItem] = []
    for session, user in rows:
        expires = session.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        active = session.revoked_at is None and expires > now
        items.append(
            AdminSessionItem(
                id=session.id,
                user_id=user.id,
                user_email=user.email,
                user_role=user.role,
                created_at=session.created_at,
                expires_at=session.expires_at,
                revoked_at=session.revoked_at,
                ip_address=session.ip_address,
                location=locate(session.ip_address),
                user_agent=session.user_agent,
                is_active=active,
            )
        )
    return AdminSessionsResponse(items=items, total=total)


@router.post("/sessions/{session_id}/revoke", status_code=status.HTTP_204_NO_CONTENT)
def revoke_session(
    session_id: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    session = db.query(AuthSession).filter(AuthSession.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.user_id == admin.id:
        # Allow revoking own other sessions, but not the current one via this path
        # (use /auth/logout for current). Still allow revoke of any including own.
        pass
    if session.revoked_at is None:
        session.revoked_at = datetime.now(timezone.utc)
        db.commit()


def require_upload_access(admin: User = Depends(require_admin)) -> User:
    if not get_settings().privacy_admin_can_view_all:
        raise HTTPException(
            status_code=403,
            detail="Viewing customers' lists is turned off (PRIVACY_ADMIN_CAN_VIEW_ALL=false)",
        )
    return admin


def _uploads(db: Session):
    """Customers' lists the admin can still download (ADMIN_DATA_DAYS)."""
    since = datetime.now(timezone.utc) - timedelta(days=get_settings().admin_data_days)
    return db.query(BulkJob, User).join(User).filter(BulkJob.created_at >= since)


@router.get("/uploads", response_model=AdminUploadsResponse)
def list_uploads(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _: User = Depends(require_upload_access),
    db: Session = Depends(get_db),
) -> AdminUploadsResponse:
    query = _uploads(db)
    rows = (
        query.order_by(BulkJob.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    keep = timedelta(days=get_settings().admin_data_days)
    return AdminUploadsResponse(
        items=[
            AdminUploadItem(
                job_id=job.id,
                user_email=owner.email,
                filename=job.filename,
                status=job.status,
                total=job.total,
                created_at=job.created_at,
                expires_at=job.created_at + keep,
                results_ready=job.status in {"completed", "cancelled"} and bool(job.result_filename),
            )
            for job, owner in rows
        ],
        total=query.count(),
    )


@router.get("/uploads/{job_id}/download")
def download_upload(
    job_id: str,
    file: Literal["original", "results"] = Query("results"),
    admin: User = Depends(require_upload_access),
    db: Session = Depends(get_db),
) -> Response:
    row = _uploads(db).filter(BulkJob.id == job_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Upload not found, or already deleted")
    job = row[0]
    logger.info("Admin %s downloaded the %s of list %s", admin.id, file, job.id)
    if file == "results":
        name = f"validated_{Path(job.filename).stem}.csv"
        return bulk._file_response(bulk._result_path(job), "text/csv", name)
    path = bulk._upload_path(job)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Uploaded file not found")
    return bulk._file_response(path, "application/octet-stream", job.filename)


@router.post("/credits/grant", response_model=AdminCreditGrantResponse)
def admin_grant_credits(
    payload: AdminCreditGrantRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminCreditGrantResponse:
    user = db.query(User).filter(User.id == payload.user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    note = (payload.note or "Admin top-up").strip() or "Admin top-up"
    balance = credit(
        db,
        user,
        payload.amount,
        reason=f"{note} (by {admin.email})",
        service_key="admin_grant",
        ref_id=str(admin.id),
    )
    return AdminCreditGrantResponse(
        user_id=user.id,
        balance=balance,
        message=f"Granted {payload.amount} credits to {user.email}",
        plan=user.plan,  # type: ignore[arg-type]
    )


@router.post("/credits/grant-pack", response_model=AdminCreditGrantResponse)
def admin_grant_pack(
    payload: AdminCreditPackGrantRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminCreditGrantResponse:
    user = db.query(User).filter(User.id == payload.user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    balance = grant_pack(db, user, payload.pack_id)
    return AdminCreditGrantResponse(
        user_id=user.id,
        balance=balance,
        message=f"Granted pack '{payload.pack_id}' to {user.email} (by {admin.email})",
        plan=user.plan,  # type: ignore[arg-type]
    )


@router.post("/credits/assign-plan", response_model=AdminCreditGrantResponse)
def admin_assign_plan(
    payload: AdminAssignPlanRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminCreditGrantResponse:
    user = db.query(User).filter(User.id == payload.user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    plan_id, balance = assign_plan(
        db,
        user,
        payload.plan_id,
        grant_credits=payload.grant_credits,
        by_email=admin.email,
        billing=payload.billing,
    )
    verb = "Assigned" if payload.grant_credits else "Set"
    return AdminCreditGrantResponse(
        user_id=user.id,
        balance=balance,
        message=(
            f"{verb} plan '{plan_id}'{billing_label(plan_id, payload.billing)} "
            f"for {user.email} (by {admin.email})"
        ),
        plan=plan_id,  # type: ignore[arg-type]
    )


@router.get("/enterprise-inquiries", response_model=EnterpriseInquiryListResponse)
def admin_enterprise_inquiries(
    limit: int = Query(50, ge=1, le=200),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> EnterpriseInquiryListResponse:
    q = db.query(EnterpriseInquiry)
    rows = q.order_by(EnterpriseInquiry.created_at.desc()).limit(limit).all()
    return EnterpriseInquiryListResponse(
        items=[EnterpriseInquiryItem.model_validate(r) for r in rows], total=q.count()
    )


@router.get("/users", response_model=UsersListResponse)
def list_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UsersListResponse:
    total = db.query(User).count()
    rows = (
        db.query(User)
        .order_by(User.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return UsersListResponse(
        items=[user_to_public(u) for u in rows],
        total=total,
    )


@router.patch("/users/{user_id}", response_model=UserPublic)
def update_user(
    user_id: int,
    payload: AdminUpdateUserRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UserPublic:
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if user.id == admin.id and payload.role == "user":
        raise HTTPException(status_code=400, detail="Cannot demote your own admin account")
    if user.id == admin.id and payload.is_active is False:
        raise HTTPException(status_code=400, detail="Cannot deactivate your own account")

    if payload.username is not None:
        assert_unique_username(db, payload.username, exclude_user_id=user.id)
        user.username = payload.username
    if payload.full_name is not None:
        user.full_name = payload.full_name
    if payload.role is not None:
        user.role = payload.role
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.password is not None:
        user.password_hash = hash_password(payload.password)
    if payload.email_verified is True:
        mark_verified(db, user, commit=False)
    elif payload.email_verified is False and user.role != "admin":
        user.email_verified_at = None

    db.commit()
    db.refresh(user)
    return user_to_public(user)


@router.post("/users/{user_id}/mfa/reset", response_model=UserPublic)
def reset_user_mfa(
    user_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UserPublic:
    """For a user who lost their phone and recovery codes: turn two-step sign-in off
    and sign them out everywhere. Not for your own account (use Account settings)."""
    if user_id == admin.id:
        raise HTTPException(status_code=400, detail="Turn off your own two-step sign-in in Account settings")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    mfa_service.disable(user)
    now = datetime.now(timezone.utc)
    db.query(AuthSession).filter(
        AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)
    ).update({AuthSession.revoked_at: now}, synchronize_session=False)
    db.commit()
    db.refresh(user)
    logger.info("Admin %s reset two-step sign-in for user %s", admin.id, user.id)
    return user_to_public(user)


@router.delete("/users/{user_id}", response_model=AdminDeleteUserResponse)
def delete_user(
    user_id: int,
    reason: str | None = Query(None, max_length=255),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminDeleteUserResponse:
    """Permanently remove a live account; keep DeletedUser archive for analytics."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    archive = archive_and_delete_user(db, user=user, admin=admin, reason=reason)
    return AdminDeleteUserResponse(
        message=f"Removed {archive.email} and archived the account record",
        deleted=DeletedUserPublic(**deleted_user_to_public(archive)),
    )


@router.post("/users/{user_id}/delete", response_model=AdminDeleteUserResponse)
def delete_user_post(
    user_id: int,
    reason: str | None = Query(None, max_length=255),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminDeleteUserResponse:
    """POST alias for environments that block DELETE — same behavior as DELETE."""
    return delete_user(user_id=user_id, reason=reason, admin=admin, db=db)


@router.get("/deleted-users", response_model=DeletedUsersListResponse)
def list_deleted_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> DeletedUsersListResponse:
    total = db.query(func.count(DeletedUser.id)).scalar() or 0
    rows = (
        db.query(DeletedUser)
        .order_by(DeletedUser.deleted_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return DeletedUsersListResponse(
        items=[DeletedUserPublic(**deleted_user_to_public(row)) for row in rows],
        total=int(total),
    )


@router.get("/users/{user_id}/services", response_model=AdminServiceGrantsResponse)
def get_user_services(
    user_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminServiceGrantsResponse:
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.role == "admin":
        raise HTTPException(status_code=400, detail="Admins do not consume product services")
    return AdminServiceGrantsResponse(
        user_id=user.id,
        email=user.email,
        grants=get_user_grants(user),
        catalog=[ServiceCatalogItem(**item) for item in SERVICE_CATALOG],
    )


@router.put("/users/{user_id}/services", response_model=AdminServiceGrantsResponse)
def put_user_services(
    user_id: int,
    payload: AdminServiceGrantsRequest,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminServiceGrantsResponse:
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.role == "admin":
        raise HTTPException(status_code=400, detail="Admins do not consume product services")
    grants = set_user_grants(user, payload.grants)
    db.add(user)
    db.commit()
    return AdminServiceGrantsResponse(
        user_id=user.id,
        email=user.email,
        grants=grants,
        catalog=[ServiceCatalogItem(**item) for item in SERVICE_CATALOG],
    )


@router.get("/analytics", response_model=AdminAnalyticsResponse)
def admin_analytics(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminAnalyticsResponse:
    now = datetime.now(timezone.utc)
    since_14 = now - timedelta(days=13)
    since_7 = now - timedelta(days=7)

    total_users = db.query(func.count(User.id)).scalar() or 0
    end_users = db.query(func.count(User.id)).filter(User.role == "user").scalar() or 0
    deleted_archives = load_deleted_metrics(db)
    deleted_users_total = len(deleted_archives)
    deleted_end_users = sum(1 for item in deleted_archives if item["row"].role == "user")
    users_ever = total_users + deleted_users_total
    end_users_ever = end_users + deleted_end_users

    new_users_14d = (
        db.query(func.count(User.id))
        .filter(User.role == "user", User.created_at >= since_14)
        .scalar()
        or 0
    )
    # Count archived end users whose accounts were created in the window
    for item in deleted_archives:
        row = item["row"]
        if row.role != "user" or not row.account_created_at:
            continue
        created = row.account_created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if created >= since_14:
            new_users_14d += 1

    active_users_7d = (
        db.query(func.count(func.distinct(Verification.user_id)))
        .filter(Verification.created_at >= since_7, Verification.user_id.isnot(None))
        .scalar()
        or 0
    )

    verifications_total = db.query(func.count(Verification.id)).scalar() or 0
    verifications_14d = (
        db.query(func.count(Verification.id)).filter(Verification.created_at >= since_14).scalar()
        or 0
    )
    bulk_jobs_total = db.query(func.count(BulkJob.id)).scalar() or 0
    bulk_jobs_14d = (
        db.query(func.count(BulkJob.id)).filter(BulkJob.created_at >= since_14).scalar() or 0
    )

    spent = (
        db.query(func.coalesce(func.sum(-CreditLedger.delta), 0))
        .filter(CreditLedger.delta < 0)
        .scalar()
        or 0
    )
    granted = (
        db.query(func.coalesce(func.sum(CreditLedger.delta), 0))
        .filter(CreditLedger.delta > 0)
        .scalar()
        or 0
    )
    refunded = (
        db.query(func.coalesce(func.sum(CreditLedger.delta), 0))
        .filter(CreditLedger.service_key == "refund_unknown", CreditLedger.delta > 0)
        .scalar()
        or 0
    )

    # Fold archived lifetime metrics so deleted accounts stay in analytics
    since_14_dates = {(since_14 + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(14)}
    for item in deleted_archives:
        row = item["row"]
        verifications_total += int(row.verification_count or 0)
        bulk_jobs_total += int(row.bulk_job_count or 0)
        spent += int(row.credits_spent or 0)
        granted += int(row.credits_granted or 0)
        refunded += int(row.credits_refunded or 0)
        for day, payload in (item["activity_by_day"] or {}).items():
            if day in since_14_dates:
                verifications_14d += int(payload.get("total") or 0)

    credits_in_wallets = db.query(func.coalesce(func.sum(CreditWallet.balance), 0)).scalar() or 0
    avg_credits = round(float(credits_in_wallets) / end_users, 1) if end_users else 0.0
    utilization = round((float(spent) / float(granted)) * 100, 1) if granted else 0.0

    plan_rows = (
        db.query(User.plan, func.count(User.id))
        .filter(User.role == "user")
        .group_by(User.plan)
        .all()
    )
    plan_distribution = {str(plan or "free"): int(count) for plan, count in plan_rows}
    for item in deleted_archives:
        if item["row"].role != "user":
            continue
        plan = str(item["plan"] or item["row"].plan or "free")
        plan_distribution[plan] = plan_distribution.get(plan, 0) + 1
    paid_users = sum(
        count for plan, count in plan_distribution.items() if plan in PAID_PLAN_IDS
    )
    paid_plan_percent = (
        round((paid_users / end_users_ever) * 100, 1) if end_users_ever else 0.0
    )

    status_rows = (
        db.query(Verification.status, func.count(Verification.id))
        .group_by(Verification.status)
        .all()
    )
    status_distribution = {str(status): int(count) for status, count in status_rows}
    for item in deleted_archives:
        for status, count in (item["status_distribution"] or {}).items():
            status_distribution[status] = status_distribution.get(status, 0) + int(count)

    def _rate(key: str) -> float:
        if not verifications_total:
            return 0.0
        return round((status_distribution.get(key, 0) / verifications_total) * 100, 1)

    # Counted per day by the database: loading every row of the window into Python took seconds
    verify_day = utc_day(db, Verification.created_at)
    activity_rows = (
        db.query(verify_day, Verification.status, func.count(Verification.id))
        .filter(Verification.created_at >= since_14)
        .group_by(verify_day, Verification.status)
        .all()
    )
    buckets: dict[str, dict[str, int]] = defaultdict(
        lambda: {"valid": 0, "invalid": 0, "risky": 0, "unknown": 0, "total": 0}
    )
    for day, row_status, count in activity_rows:
        day = str(day)[:10]
        buckets[day][row_status] = buckets[day].get(row_status, 0) + int(count)
        buckets[day]["total"] += int(count)
    for item in deleted_archives:
        for day, payload in (item["activity_by_day"] or {}).items():
            if day not in since_14_dates:
                continue
            bucket = buckets[day]
            for key in ("valid", "invalid", "risky", "unknown", "total"):
                bucket[key] = bucket.get(key, 0) + int(payload.get(key) or 0)
    activity_14d = []
    for i in range(14):
        day = (since_14 + timedelta(days=i)).strftime("%Y-%m-%d")
        data = buckets.get(day, {"valid": 0, "invalid": 0, "risky": 0, "unknown": 0, "total": 0})
        activity_14d.append({"date": day, **data})

    burn_buckets: dict[str, int] = defaultdict(int)
    grant_buckets: dict[str, int] = defaultdict(int)
    ledger_day = utc_day(db, CreditLedger.created_at)
    ledger_rows = (
        db.query(
            ledger_day,
            func.sum(case((CreditLedger.delta < 0, -CreditLedger.delta), else_=0)),
            func.sum(case((CreditLedger.delta > 0, CreditLedger.delta), else_=0)),
        )
        .filter(CreditLedger.created_at >= since_14)
        .group_by(ledger_day)
        .all()
    )
    for day, day_spent, day_granted in ledger_rows:
        day = str(day)[:10]
        burn_buckets[day] += int(day_spent or 0)
        grant_buckets[day] += int(day_granted or 0)
    for item in deleted_archives:
        for day, payload in (item["credits_by_day"] or {}).items():
            if day not in since_14_dates:
                continue
            burn_buckets[day] += int(payload.get("spent") or 0)
            grant_buckets[day] += int(payload.get("granted") or 0)
    credits_burn_14d = []
    for i in range(14):
        day = (since_14 + timedelta(days=i)).strftime("%Y-%m-%d")
        credits_burn_14d.append(
            {
                "date": day,
                "spent": burn_buckets.get(day, 0),
                "granted": grant_buckets.get(day, 0),
            }
        )

    service_agg: dict[str, dict[str, int]] = defaultdict(lambda: {"count": 0, "credits": 0})
    service_rows = (
        db.query(CreditLedger.service_key, func.count(CreditLedger.id), func.sum(-CreditLedger.delta))
        .filter(CreditLedger.delta < 0, CreditLedger.service_key.isnot(None))
        .group_by(CreditLedger.service_key)
        .all()
    )
    for key, count, credits in service_rows:
        service = key or "unknown"
        service_agg[service]["count"] += int(count)
        service_agg[service]["credits"] += int(credits or 0)
    for item in deleted_archives:
        for entry in item["top_services"] or []:
            service = str(entry.get("service") or "unknown")
            service_agg[service]["count"] += int(entry.get("count") or 0)
            service_agg[service]["credits"] += int(entry.get("credits") or 0)
    top_services = sorted(
        [
            {"service": service, "count": vals["count"], "credits": vals["credits"]}
            for service, vals in service_agg.items()
        ],
        key=lambda row: row["count"],
        reverse=True,
    )[:10]

    recent_deletion_rows = (
        db.query(DeletedUser).order_by(DeletedUser.deleted_at.desc()).limit(8).all()
    )
    recent_deletions = [
        DeletedUserPublic(**deleted_user_to_public(row)) for row in recent_deletion_rows
    ]

    insights: list[AdminAnalyticsInsight] = []
    if deleted_users_total:
        insights.append(
            AdminAnalyticsInsight(
                severity="info",
                title="Deleted accounts retained in analytics",
                detail=(
                    f"{deleted_users_total} removed account(s) are archived. "
                    "Their historical verifications and credit activity remain in these totals."
                ),
            )
        )
    if end_users == 0 and deleted_users_total == 0:
        insights.append(
            AdminAnalyticsInsight(
                severity="info",
                title="No customers yet",
                detail="Create end-user accounts and assign plans to start collecting platform analytics.",
            )
        )
    elif end_users_ever > 0:
        if paid_plan_percent < 20 and end_users_ever >= 3:
            insights.append(
                AdminAnalyticsInsight(
                    severity="warning",
                    title="Low paid conversion",
                    detail=(
                        f"Only {paid_plan_percent}% of end users are on paid plans. "
                        "Assign Starter+ for active accounts or run a pack top-up campaign."
                    ),
                )
            )
        elif paid_plan_percent >= 50:
            insights.append(
                AdminAnalyticsInsight(
                    severity="positive",
                    title="Healthy paid mix",
                    detail=f"{paid_plan_percent}% of customers are on paid plans — strong monetization signal.",
                )
            )

        if utilization < 15 and int(granted) > 200:
            insights.append(
                AdminAnalyticsInsight(
                    severity="warning",
                    title="Credits under-utilized",
                    detail=(
                        f"Only {utilization}% of granted credits have been spent. "
                        "Customers may need onboarding nudges or tighter free-tier allotments."
                    ),
                )
            )
        elif utilization >= 70:
            insights.append(
                AdminAnalyticsInsight(
                    severity="positive",
                    title="Strong credit utilization",
                    detail=f"{utilization}% of granted credits are consumed — demand is healthy.",
                )
            )

        if _rate("invalid") >= 35:
            insights.append(
                AdminAnalyticsInsight(
                    severity="critical",
                    title="High invalid rate",
                    detail=(
                        f"{_rate('invalid')}% of all verifications are invalid. "
                        "Expect cleanup demand; promote bulk verification to heavy users."
                    ),
                )
            )
        elif _rate("valid") >= 70:
            insights.append(
                AdminAnalyticsInsight(
                    severity="positive",
                    title="Clean list quality",
                    detail=f"{_rate('valid')}% valid overall — customers are verifying relatively healthy lists.",
                )
            )

        if _rate("unknown") >= 25:
            insights.append(
                AdminAnalyticsInsight(
                    severity="info",
                    title="Elevated unknown results",
                    detail=(
                        f"{_rate('unknown')}% unknown (fair-billed). "
                        "SMTP/provider limits may be affecting confidence — monitor refund volume."
                    ),
                )
            )

        if active_users_7d == 0 and end_users > 0:
            insights.append(
                AdminAnalyticsInsight(
                    severity="warning",
                    title="No active usage this week",
                    detail="No end users verified emails in the last 7 days. Check grants, balances, and outreach.",
                )
            )
        elif end_users and active_users_7d / end_users < 0.25 and end_users >= 4:
            insights.append(
                AdminAnalyticsInsight(
                    severity="warning",
                    title="Low weekly engagement",
                    detail=(
                        f"Only {active_users_7d} of {end_users} live customers verified this week. "
                        "Review dormant accounts and service grants."
                    ),
                )
            )

        if top_services:
            lead = top_services[0]
            insights.append(
                AdminAnalyticsInsight(
                    severity="info",
                    title=f"Top demand: {lead['service']}",
                    detail=(
                        f"{lead['count']} billable events ({lead['credits']} credits). "
                        "Prioritize reliability and capacity for this service."
                    ),
                )
            )

        if int(refunded) > 0 and int(spent) > 0:
            refund_pct = round((float(refunded) / float(spent)) * 100, 1)
            insights.append(
                AdminAnalyticsInsight(
                    severity="info",
                    title="Fair-billing refunds",
                    detail=f"{int(refunded)} credits refunded for unknown results (~{refund_pct}% of spend).",
                )
            )

        if new_users_14d > 0:
            insights.append(
                AdminAnalyticsInsight(
                    severity="positive",
                    title="New customer growth",
                    detail=f"{new_users_14d} new end user(s) joined in the last 14 days.",
                )
            )

    if not insights:
        insights.append(
            AdminAnalyticsInsight(
                severity="info",
                title="Baseline established",
                detail="Keep collecting usage — insights will sharpen as verification and credit volume grows.",
            )
        )

    return AdminAnalyticsResponse(
        total_users=total_users,
        end_users=end_users,
        deleted_users_total=deleted_users_total,
        users_ever=users_ever,
        active_users_7d=int(active_users_7d),
        new_users_14d=int(new_users_14d),
        verifications_total=int(verifications_total),
        verifications_14d=int(verifications_14d),
        bulk_jobs_total=int(bulk_jobs_total),
        bulk_jobs_14d=int(bulk_jobs_14d),
        credits_spent_total=int(spent),
        credits_granted_total=int(granted),
        credits_refunded_total=int(refunded),
        credits_in_wallets=int(credits_in_wallets),
        avg_credits_per_user=avg_credits,
        utilization_rate=utilization,
        paid_plan_percent=paid_plan_percent,
        valid_rate=_rate("valid"),
        invalid_rate=_rate("invalid"),
        risky_rate=_rate("risky"),
        unknown_rate=_rate("unknown"),
        plan_distribution=plan_distribution,
        status_distribution=status_distribution,
        activity_14d=activity_14d,
        credits_burn_14d=credits_burn_14d,
        top_services=top_services,
        recent_deletions=recent_deletions,
        insights=insights,
        revenue=AdminRevenue(**revenue_metrics(db, now)),
    )


@router.get("/queries/user", response_model=AdminQueryResponse)
def admin_query_user(
    q: str = Query(..., min_length=1, max_length=320),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminQueryResponse:
    term = q.strip().lower()
    user = None
    if term.isdigit():
        user = db.query(User).filter(User.id == int(term)).first()
    if user is None:
        user = db.query(User).filter(User.email == term).first()
    if user is None:
        user = db.query(User).filter(User.username == term).first()
    if user is None:
        user = db.query(User).filter(User.email.ilike(f"%{term}%")).first()
    if user is None:
        user = db.query(User).filter(User.username.ilike(f"%{term}%")).first()
    if user is None:
        return AdminQueryResponse(
            query=q,
            matched=False,
            result=None,
            message="No user matched that id, email, or username",
        )

    wallet = get_or_create_wallet(db, user.id)
    db.commit()
    verification_count = (
        db.query(func.count(Verification.id)).filter(Verification.user_id == user.id).scalar() or 0
    )
    bulk_job_count = (
        db.query(func.count(BulkJob.id)).filter(BulkJob.user_id == user.id).scalar() or 0
    )
    ledger_rows = (
        db.query(CreditLedger)
        .filter(CreditLedger.user_id == user.id)
        .order_by(CreditLedger.created_at.desc())
        .limit(15)
        .all()
    )
    return AdminQueryResponse(
        query=q,
        matched=True,
        result=AdminQueryUserResult(
            user=user_to_public(user),
            balance=wallet.balance,
            grants=get_user_grants(user) if user.role != "admin" else {},
            verification_count=int(verification_count),
            bulk_job_count=int(bulk_job_count),
            recent_ledger=[CreditLedgerItem.model_validate(r) for r in ledger_rows],
        ),
        message=None,
    )
