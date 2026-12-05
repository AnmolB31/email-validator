"""Email verification: prove the person who signed up owns the address.

* New email/password accounts get a single-use link (24 h by default).
* Until they click it they can sign in, but every product service answers 403.
* A link only verifies the address it was sent to.
* Google sign-in (Google proved the address), admin-created accounts and a
  completed password reset (the user read mail sent to the address) also
  count as verified.
* Changing the address of a verified account sends a link to the NEW address;
  the account keeps its old address until that link is opened.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from html import escape

from fastapi import HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AuthSession, EmailVerificationToken, User
from app.services.account_events import mask_email, record_event
from app.services.mailer import send_email, send_email_now
from app.services.request_meta import client_meta

SIGNUP = "signup"
EMAIL_CHANGE = "email_change"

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


def _retire_links(db: Session, user: User, purpose: str | None, now: datetime) -> None:
    q = db.query(EmailVerificationToken).filter(
        EmailVerificationToken.user_id == user.id, EmailVerificationToken.used_at.is_(None)
    )
    if purpose is not None:
        q = q.filter(EmailVerificationToken.purpose == purpose)
    q.update({EmailVerificationToken.used_at: now}, synchronize_session=False)


def mark_verified(db: Session, user: User, *, commit: bool = True) -> None:
    """Mark the user's current address verified and retire outstanding sign-up links.

    A pending email change (a different address) is left alone.
    """
    now = datetime.now(timezone.utc)
    if user.email_verified_at is None:
        user.email_verified_at = now
        record_event(db, user, "email_verified", detail=mask_email(user.email))
    _retire_links(db, user, SIGNUP, now)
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


def _latest_link(db: Session, user: User, purpose: str) -> EmailVerificationToken | None:
    return (
        db.query(EmailVerificationToken)
        .filter(
            EmailVerificationToken.user_id == user.id, EmailVerificationToken.purpose == purpose
        )
        .order_by(EmailVerificationToken.created_at.desc())
        .first()
    )


def _in_cooldown(row: EmailVerificationToken | None, now: datetime) -> bool:
    return row is not None and now - _aware(row.created_at) < timedelta(
        seconds=get_settings().email_verification_cooldown_seconds
    )


def _new_link(
    db: Session, user: User, purpose: str, email: str, now: datetime, ip: str | None = None
) -> str:
    """Retire older links of this purpose and store a new one (caller commits)."""
    _retire_links(db, user, purpose, now)
    raw = secrets.token_urlsafe(32)
    db.add(
        EmailVerificationToken(
            user_id=user.id,
            purpose=purpose,
            email=email,
            token_hash=_hash(raw),
            created_at=now,
            expires_at=now + timedelta(hours=get_settings().email_verification_token_hours),
            requested_ip=ip,
        )
    )
    return raw


def _deliver(to: str, subject: str, text: str, html: str, *, wait: bool, what: str) -> None:
    settings = get_settings()
    if settings.mail_enabled:
        if wait:
            if not send_email_now(to, subject, text, html):
                raise MailDeliveryError(f"{what} email could not be sent")
        else:
            send_email(to, subject, text, html)
    elif settings.is_production:
        logger.error("%s email not sent: MAIL_SMTP_HOST is not set", what)


def _button(link: str, label: str) -> str:
    return (
        f'<p><a href="{escape(link)}" style="display:inline-block;padding:10px 18px;'
        f'background:#ea580c;color:#fff;border-radius:6px;text-decoration:none">'
        f"{escape(label)}</a></p>"
    )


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
    if respect_cooldown and _in_cooldown(_latest_link(db, user, SIGNUP), now):
        return None
    raw = _new_link(db, user, SIGNUP, user.email, now)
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
        + _button(link, "Verify email address")
        + f"<p>The link is valid for {hours} hours.</p>"
        f"<p>If you did not create a {escape(app_name)} account, ignore this email.</p>"
    )
    subject = f"Verify your email for {app_name}"
    if not settings.is_production:
        # Local development only: lets you continue even when the mail relay is misconfigured
        logger.warning("Development email verification link for %s: %s", user.email, link)
    _deliver(user.email, subject, text, html, wait=wait, what="Verification")
    return raw


EMAIL_IN_USE = "That email address is already used by another account."


def _email_taken(db: Session, email: str, user_id: int) -> bool:
    return db.query(User.id).filter(User.email == email, User.id != user_id).first() is not None


def pending_email_change(db: Session, user: User) -> EmailVerificationToken | None:
    """The open email-change request, if any (unused and not expired)."""
    row = _latest_link(db, user, EMAIL_CHANGE)
    if row is None or row.used_at is not None:
        return None
    if _aware(row.expires_at) <= datetime.now(timezone.utc):
        return None
    return row


def cancel_email_change(db: Session, user: User) -> None:
    _retire_links(db, user, EMAIL_CHANGE, datetime.now(timezone.utc))
    db.commit()


def request_email_change(
    db: Session,
    user: User,
    new_email: str,
    *,
    request: Request | None = None,
    respect_cooldown: bool = True,
) -> str | None:
    """Start changing the account's email address. Returns the raw token (tests).

    * Account not verified yet (still signing up): the address is replaced at
      once and a fresh sign-up link goes to it, so a typo at sign-up can be fixed.
    * Verified account: a confirmation link goes to the NEW address and the
      account keeps the old one until the link is opened. The old address is
      told about the request.

    Raises MailDeliveryError when the link email cannot be sent.
    """
    settings = get_settings()
    new_email = (new_email or "").strip().lower()
    if new_email == user.email:
        raise HTTPException(status_code=400, detail="That is already your email address.")
    if _email_taken(db, new_email, user.id):
        raise HTTPException(status_code=400, detail=EMAIL_IN_USE)
    now = datetime.now(timezone.utc)
    ip, _ = client_meta(request)

    if not is_verified(user):
        old = user.email
        user.email = new_email
        record_event(
            db, user, "email_changed",
            detail=f"{mask_email(old)} → {mask_email(new_email)} (before verification)",
            request=request,
        )
        _retire_links(db, user, None, now)
        db.commit()
        db.refresh(user)
        return send_verification_email(db, user, respect_cooldown=False, wait=True)

    if respect_cooldown and _in_cooldown(_latest_link(db, user, EMAIL_CHANGE), now):
        cooldown = settings.email_verification_cooldown_seconds
        raise HTTPException(
            status_code=429,
            detail=f"A confirmation link was sent less than {cooldown} seconds ago. "
            "Check that inbox and its spam folder.",
        )
    raw = _new_link(db, user, EMAIL_CHANGE, new_email, now, ip)
    record_event(
        db, user, "email_change_requested",
        detail=f"{mask_email(user.email)} → {mask_email(new_email)}",
        request=request,
    )
    db.commit()

    link = f"{settings.public_app_url}/verify-email?token={raw}"
    hours = settings.email_verification_token_hours
    name = user.full_name or user.username or "there"
    app_name = settings.app_name
    text = (
        f"Hi {name},\n\n"
        f"Confirm that you want to use this address for your {app_name} account:\n{link}\n\n"
        f"Until you do, your account keeps using its current address. "
        f"The link is valid for {hours} hours.\n\n"
        f"If you did not ask for this, ignore this email.\n"
    )
    html = (
        f"<p>Hi {escape(name)},</p>"
        f"<p>Confirm that you want to use this address for your {escape(app_name)} account.</p>"
        + _button(link, "Confirm new email address")
        + f"<p>Until you do, your account keeps using its current address. "
        f"The link is valid for {hours} hours.</p>"
        f"<p>If you did not ask for this, ignore this email.</p>"
    )
    if not settings.is_production:
        logger.warning("Development email change link for %s: %s", new_email, link)
    _deliver(new_email, f"Confirm your new email for {app_name}", text, html,
             wait=True, what="Email change")
    notify(
        user.email,
        f"Email change requested for your {app_name} account",
        f"Someone (hopefully you) asked to change the email address of your {app_name} "
        f"account to {mask_email(new_email)}. Nothing changes unless the link sent to "
        f"that address is opened. If this wasn't you, change your password now.",
    )
    return raw


def notify(to: str, subject: str, message: str) -> None:
    """Best-effort security notice (background, never raises)."""
    if not get_settings().mail_enabled:
        return
    name = get_settings().app_name
    send_email(
        to, subject, f"{message}\n\n— {name}\n", f"<p>{escape(message)}</p><p>— {escape(name)}</p>"
    )


def _apply_email_change(db: Session, user: User, row: EmailVerificationToken, now: datetime) -> None:
    if _email_taken(db, row.email, user.id):
        raise HTTPException(status_code=400, detail=EMAIL_IN_USE)
    old = user.email
    user.email = row.email
    user.email_verified_at = now
    _retire_links(db, user, None, now)
    record_event(db, user, "email_changed", detail=f"{mask_email(old)} → {mask_email(row.email)}")
    # Other devices signed in under the old address are signed out
    db.query(AuthSession).filter(
        AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)
    ).update({AuthSession.revoked_at: now}, synchronize_session=False)
    db.commit()
    db.refresh(user)
    notify(
        old,
        f"Your {get_settings().app_name} email address was changed",
        f"The email address of your account was changed to {mask_email(row.email)}. "
        "If this wasn't you, contact support immediately.",
    )
    logger.info("Email changed for user %s", user.id)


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
    if row is None or user is None or not user.is_active:
        raise HTTPException(status_code=400, detail=INVALID_LINK)
    same_address = row.email.lower() == user.email.lower()
    if row.used_at is not None:
        # Link clicked twice (e.g. a mail scanner, then the user): fine if it took effect
        if same_address and is_verified(user):
            return user
        raise HTTPException(status_code=400, detail=INVALID_LINK)
    if _aware(row.expires_at) <= now:
        raise HTTPException(status_code=400, detail=INVALID_LINK)

    if row.purpose == EMAIL_CHANGE:
        _apply_email_change(db, user, row, now)
        return user

    # Sign-up link: proves ownership of the address it was sent to, not a later one
    if not same_address:
        raise HTTPException(status_code=400, detail=INVALID_LINK)
    mark_verified(db, user)
    db.refresh(user)
    logger.info("Email verified for user %s", user.id)
    return user
