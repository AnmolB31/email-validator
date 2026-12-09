"""Account settings for every signed-in user: profile, email, password, history.

Unverified accounts can use these too (so a typo at sign-up can be fixed).
API keys cannot: account changes need a signed-in session.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models import User
from app.schemas import MessageResponse, UserPublic
from app.services.geoip import locate
from app.services.account_events import recent_events
from app.services.account_settings import (
    change_password,
    require_current_password,
    update_profile,
)
from app.services.account_validation import (
    validate_email_address_value,
    validate_full_name,
    validate_password,
    validate_username,
)
from app.services.email_verification import (
    MailDeliveryError,
    cancel_email_change,
    pending_email_change,
    request_email_change,
)
from app.services.users_public import user_to_public

router = APIRouter(prefix="/api/v1/account", tags=["account settings"])

MAIL_FAILED = "We could not send the email right now. Please try again in a few minutes."


def session_user(request: Request, user: User = Depends(get_current_user)) -> User:
    if getattr(request.state, "auth_via_api_key", False):
        raise HTTPException(status_code=403, detail="Manage your account from the dashboard")
    return user


class AccountEventOut(BaseModel):
    event_type: str
    detail: str | None = None
    ip_address: str | None = None
    location: str | None = None  # "City, Region, Country" of ip_address
    created_at: datetime


class AccountProfile(BaseModel):
    user: UserPublic
    pending_email: str | None = None
    pending_email_expires_at: datetime | None = None
    password_changed_at: datetime | None = None
    last_login_at: datetime | None = None
    events: list[AccountEventOut] = []


class ProfileUpdate(BaseModel):
    username: str | None = Field(default=None, max_length=30)
    full_name: str | None = Field(default=None, max_length=120)

    @field_validator("username")
    @classmethod
    def _username(cls, v: str | None) -> str | None:
        return None if v is None else validate_username(v)

    @field_validator("full_name")
    @classmethod
    def _full_name(cls, v: str | None) -> str | None:
        return None if v is None else validate_full_name(v)


class PasswordChange(BaseModel):
    current_password: str | None = Field(default=None, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _password(cls, v: str) -> str:
        return validate_password(v)


class EmailChange(BaseModel):
    new_email: EmailStr
    current_password: str | None = Field(default=None, max_length=128)

    @field_validator("new_email")
    @classmethod
    def _email(cls, v: str) -> str:
        return validate_email_address_value(str(v))


def _profile(db: Session, user: User) -> AccountProfile:
    pending = pending_email_change(db, user)
    return AccountProfile(
        user=user_to_public(user),
        pending_email=pending.email if pending else None,
        pending_email_expires_at=pending.expires_at if pending else None,
        password_changed_at=user.password_changed_at,
        last_login_at=user.last_login_at,
        events=[
            AccountEventOut(
                event_type=e.event_type,
                detail=e.detail,
                ip_address=e.ip_address,
                location=locate(e.ip_address),
                created_at=e.created_at,
            )
            for e in recent_events(db, user)
        ],
    )


@router.get("/profile", response_model=AccountProfile)
def get_profile(user: User = Depends(session_user), db: Session = Depends(get_db)) -> AccountProfile:
    return _profile(db, user)


@router.patch("/profile", response_model=AccountProfile)
def patch_profile(
    payload: ProfileUpdate,
    request: Request,
    user: User = Depends(session_user),
    db: Session = Depends(get_db),
) -> AccountProfile:
    update_profile(
        db, user, username=payload.username, full_name=payload.full_name, request=request
    )
    return _profile(db, user)


@router.post("/password", response_model=MessageResponse)
def post_password(
    payload: PasswordChange,
    request: Request,
    user: User = Depends(session_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    had_password = not (user.password_hash or "").startswith("!")
    signed_out = change_password(
        db,
        user,
        current_password=payload.current_password,
        new_password=payload.new_password,
        keep_session_id=getattr(request.state, "auth_session_id", None),
        request=request,
    )
    msg = "Your password has been changed." if had_password else "Your password has been set."
    if signed_out:
        msg += f" {signed_out} other session{'s' if signed_out != 1 else ''} signed out."
    return MessageResponse(message=msg)


@router.post("/email", response_model=AccountProfile)
def post_email(
    payload: EmailChange,
    request: Request,
    user: User = Depends(session_user),
    db: Session = Depends(get_db),
) -> AccountProfile:
    # A stolen session alone must not be enough to take the account over
    if user.email_verified_at is not None:
        require_current_password(user, payload.current_password)
    try:
        request_email_change(db, user, str(payload.new_email), request=request)
    except MailDeliveryError:
        raise HTTPException(status_code=502, detail=MAIL_FAILED) from None
    db.refresh(user)
    return _profile(db, user)


@router.post("/email/resend", response_model=AccountProfile)
def resend_email_change(
    request: Request,
    user: User = Depends(session_user),
    db: Session = Depends(get_db),
) -> AccountProfile:
    pending = pending_email_change(db, user)
    if pending is None:
        raise HTTPException(status_code=400, detail="There is no email change waiting for confirmation.")
    try:
        request_email_change(db, user, pending.email, request=request)
    except MailDeliveryError:
        raise HTTPException(status_code=502, detail=MAIL_FAILED) from None
    return _profile(db, user)


@router.delete("/email/pending", response_model=AccountProfile)
def delete_pending_email(
    user: User = Depends(session_user), db: Session = Depends(get_db)
) -> AccountProfile:
    cancel_email_change(db, user)
    return _profile(db, user)


@router.get("/events", response_model=list[AccountEventOut])
def list_events(
    limit: int = Query(default=50, ge=1, le=200),
    user: User = Depends(session_user),
    db: Session = Depends(get_db),
) -> list[AccountEventOut]:
    return [
        AccountEventOut(
            event_type=e.event_type,
            detail=e.detail,
            ip_address=e.ip_address,
            location=locate(e.ip_address),
            created_at=e.created_at,
        )
        for e in recent_events(db, user, limit=limit)
    ]
