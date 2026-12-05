"""Forgot-password flow: single-use, short-lived, hashed reset tokens.

* The API answers the same way whether or not the email has an account, so it
  cannot be used to find out who is registered.
* Only a SHA-256 hash of the token is stored; the raw token exists only in the
  emailed link.
* A new request invalidates older links; a successful reset invalidates all
  links and signs the account out everywhere.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from html import escape

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AuthSession, PasswordResetToken, User
from app.services.account_events import record_event
from app.services.email_verification import mark_verified
from app.services.mailer import send_email
from app.services.security import hash_password

logger = logging.getLogger("vali-mail.auth")

INVALID_LINK = "This reset link is invalid or has expired. Request a new one."


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def request_password_reset(db: Session, email: str, *, ip: str | None = None) -> str | None:
    """Create a token and email the link. Returns the raw token (for tests) or None."""
    settings = get_settings()
    email = (email or "").strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if user is None or not user.is_active:
        return None

    now = datetime.now(timezone.utc)
    latest = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.user_id == user.id)
        .order_by(PasswordResetToken.created_at.desc())
        .first()
    )
    if latest is not None and now - _aware(latest.created_at) < timedelta(
        seconds=settings.password_reset_cooldown_seconds
    ):
        return None  # silently throttle repeated requests

    # Only the newest link works
    db.query(PasswordResetToken).filter(
        PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None)
    ).update({PasswordResetToken.used_at: now}, synchronize_session=False)

    raw = secrets.token_urlsafe(32)
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=_hash(raw),
            created_at=now,
            expires_at=now + timedelta(minutes=settings.password_reset_token_minutes),
            requested_ip=(ip or "")[:64] or None,
        )
    )
    db.commit()

    link = f"{settings.public_app_url}/reset-password?token={raw}"
    minutes = settings.password_reset_token_minutes
    name = user.full_name or user.username or "there"
    text = (
        f"Hi {name},\n\n"
        f"We received a request to reset the password for your {settings.app_name} account.\n\n"
        f"Reset your password (link valid for {minutes} minutes):\n{link}\n\n"
        "If you did not ask for this, ignore this email — your password stays the same.\n"
    )
    html = (
        f"<p>Hi {escape(name)},</p>"
        f"<p>We received a request to reset the password for your "
        f"{escape(settings.app_name)} account.</p>"
        f'<p><a href="{escape(link)}" style="display:inline-block;padding:10px 18px;'
        f'background:#ea580c;color:#fff;border-radius:6px;text-decoration:none">'
        f"Reset password</a></p>"
        f"<p>This link is valid for {minutes} minutes and can be used once.</p>"
        f"<p>If you did not ask for this, ignore this email — your password stays the same.</p>"
    )
    if not settings.is_production:
        # Local development only: lets you continue even when the mail relay is misconfigured
        logger.warning("Development password reset link for %s: %s", user.email, link)
    if settings.mail_enabled:
        send_email(user.email, f"Reset your {settings.app_name} password", text, html)
    elif settings.is_production:
        logger.error("Password reset requested but MAIL_SMTP_HOST is not configured")
    return raw


def _valid_token(db: Session, token: str) -> PasswordResetToken:
    if not token or len(token) > 200:
        raise HTTPException(status_code=400, detail=INVALID_LINK)
    row = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.token_hash == _hash(token))
        .first()
    )
    now = datetime.now(timezone.utc)
    if row is None or row.used_at is not None or _aware(row.expires_at) <= now:
        raise HTTPException(status_code=400, detail=INVALID_LINK)
    return row


def check_reset_token(db: Session, token: str) -> None:
    _valid_token(db, token)


def reset_password(
    db: Session, token: str, new_password: str, *, request: Request | None = None
) -> User:
    row = _valid_token(db, token)
    user = db.query(User).filter(User.id == row.user_id).first()
    if user is None or not user.is_active:
        raise HTTPException(status_code=400, detail=INVALID_LINK)

    now = datetime.now(timezone.utc)
    user.password_hash = hash_password(new_password)
    user.password_changed_at = now
    record_event(db, user, "password_reset", request=request)
    db.query(PasswordResetToken).filter(
        PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None)
    ).update({PasswordResetToken.used_at: now}, synchronize_session=False)
    # Reading mail sent to the address proves the user owns it
    mark_verified(db, user, commit=False)
    # Whoever knew the old password is signed out everywhere
    db.query(AuthSession).filter(
        AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)
    ).update({AuthSession.revoked_at: now}, synchronize_session=False)
    db.commit()
    db.refresh(user)
    logger.info("Password reset completed for user %s", user.id)
    return user
