"""Email verification: prove the person who signed up owns the address.

* New email/password accounts get a single-use link (24 h by default).
* Until they click it they can sign in, but every product service answers 403.
* A link only verifies the address it was sent to.
* Google sign-in (Google proved the address), admin-created accounts and a
  completed password reset (the user read mail sent to the address) also
  count as verified.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from html import escape

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import EmailVerificationToken, User
from app.services.mailer import send_email, send_email_now

logger = logging.getLogger("vali-mail.auth")

INVALID_LINK = "This verification link is invalid or has expired. Sign in and request a new one."
NOT_VERIFIED = (
    "Verify your email address to use Vali-Mail services. "
    "Check your inbox for the link, or request a new one."
)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def is_verified(user: User) -> bool:
    return user.email_verified_at is not None


def mark_verified(db: Session, user: User, *, commit: bool = True) -> None:
    """Mark the user's current address verified and retire outstanding links."""
    now = datetime.now(timezone.utc)
    if user.email_verified_at is None:
        user.email_verified_at = now
    db.query(EmailVerificationToken).filter(
        EmailVerificationToken.user_id == user.id, EmailVerificationToken.used_at.is_(None)
    ).update({EmailVerificationToken.used_at: now}, synchronize_session=False)
    if commit:
        db.commit()


def assert_email_verified(user: User) -> None:
    """Gate for product services. Admins are exempt (they cannot use services anyway)."""
    if user.role == "admin" or is_verified(user):
        return
    if not get_settings().require_email_verification:
        return
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=NOT_VERIFIED)


class MailDeliveryError(RuntimeError):
    """The SMTP relay refused or could not be reached (details are in the server log)."""


def send_verification_email(
    db: Session, user: User, *, respect_cooldown: bool = True, wait: bool = False
) -> str | None:
    """Issue a new link (older ones stop working) and email it.

    Returns the raw token (used by tests), or None when nothing was sent
    (already verified, or asked again within the cooldown).
    With wait=True the email is sent before returning and MailDeliveryError
    is raised if the SMTP server rejects it, so the user can be told.
    """
    settings = get_settings()
    if is_verified(user):
        return None
    now = datetime.now(timezone.utc)
    if respect_cooldown:
        latest = (
            db.query(EmailVerificationToken)
            .filter(EmailVerificationToken.user_id == user.id)
            .order_by(EmailVerificationToken.created_at.desc())
            .first()
        )
        if latest is not None and now - _aware(latest.created_at) < timedelta(
            seconds=settings.email_verification_cooldown_seconds
        ):
            return None

    db.query(EmailVerificationToken).filter(
        EmailVerificationToken.user_id == user.id, EmailVerificationToken.used_at.is_(None)
    ).update({EmailVerificationToken.used_at: now}, synchronize_session=False)
    raw = secrets.token_urlsafe(32)
    db.add(
        EmailVerificationToken(
            user_id=user.id,
            email=user.email,
            token_hash=_hash(raw),
            created_at=now,
            expires_at=now + timedelta(hours=settings.email_verification_token_hours),
        )
    )
    db.commit()

    link = f"{settings.public_app_url}/verify-email?token={raw}"
    hours = settings.email_verification_token_hours
    name = user.full_name or user.username or "there"
    app_name = settings.app_name
    text = (
        f"Hi {name},\n\n"
        f"Confirm your email address to activate your {app_name} account:\n{link}\n\n"
        f"The link is valid for {hours} hours.\n\n"
        f"If you did not create a {app_name} account, ignore this email.\n"
    )
    html = (
        f"<p>Hi {escape(name)},</p>"
        f"<p>Confirm your email address to activate your {escape(app_name)} account.</p>"
        f'<p><a href="{escape(link)}" style="display:inline-block;padding:10px 18px;'
        f'background:#ea580c;color:#fff;border-radius:6px;text-decoration:none">'
        f"Verify email address</a></p>"
        f"<p>The link is valid for {hours} hours.</p>"
        f"<p>If you did not create a {escape(app_name)} account, ignore this email.</p>"
    )
    subject = f"Verify your email for {app_name}"
    if not settings.is_production:
        # Local development only: lets you continue even when the mail relay is misconfigured
        logger.warning("Development email verification link for %s: %s", user.email, link)
    if settings.mail_enabled:
        if wait:
            if not send_email_now(user.email, subject, text, html):
                raise MailDeliveryError("verification email could not be sent")
        else:
            send_email(user.email, subject, text, html)
    elif settings.is_production:
        logger.error("Verification email for user %s not sent: MAIL_SMTP_HOST is not set", user.id)
    return raw


def verify_email_token(db: Session, token: str) -> User:
    if not token or len(token) > 200:
        raise HTTPException(status_code=400, detail=INVALID_LINK)
    row = (
        db.query(EmailVerificationToken)
        .filter(EmailVerificationToken.token_hash == _hash(token))
        .first()
    )
    now = datetime.now(timezone.utc)
    user = db.query(User).filter(User.id == row.user_id).first() if row is not None else None
    if user is not None and row is not None and row.used_at is not None and is_verified(user):
        return user  # link clicked twice (e.g. mail scanner, then the user): fine
    if (
        row is None
        or user is None
        or row.used_at is not None
        or _aware(row.expires_at) <= now
        # The link proves ownership of the address it was sent to, not a later one
        or row.email.lower() != user.email.lower()
    ):
        raise HTTPException(status_code=400, detail=INVALID_LINK)
    if not user.is_active:
        raise HTTPException(status_code=400, detail=INVALID_LINK)
    mark_verified(db, user)
    db.refresh(user)
    logger.info("Email verified for user %s", user.id)
    return user
