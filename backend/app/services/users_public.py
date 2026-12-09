"""Map ORM users to API-safe public payloads."""

from __future__ import annotations

from app.models import User
from app.schemas import UserPublic
from app.services.credits import PLAN_IDS
from app.services.mfa import mfa_enabled, recovery_codes_left
from app.services.service_access import get_user_grants


def user_to_public(user: User) -> UserPublic:
    plan = (user.plan or "free").lower()
    if plan not in PLAN_IDS:
        plan = "free"
    return UserPublic(
        id=user.id,
        email=user.email,
        username=getattr(user, "username", "") or "",
        full_name=user.full_name,
        role=user.role,  # type: ignore[arg-type]
        plan=plan,  # type: ignore[arg-type]
        plan_period_start=user.plan_period_start,
        is_active=user.is_active,
        email_verified=user.email_verified_at is not None,
        created_at=user.created_at,
        has_password=not (user.password_hash or "").startswith("!"),
        google_linked=bool(getattr(user, "google_sub", None)),
        mfa_enabled=mfa_enabled(user),
        mfa_recovery_codes_left=recovery_codes_left(user) if mfa_enabled(user) else 0,
        service_grants=None if user.role == "admin" else get_user_grants(user),
    )
