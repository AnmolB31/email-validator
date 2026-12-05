"""Self-service account changes: name, username, password."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AuthSession, PasswordResetToken, User
from app.services.account_events import record_event
from app.services.account_validation import assert_unique_username
from app.services.email_verification import notify
from app.services.security import hash_password, verify_password

logger = logging.getLogger("vali-mail.auth")

WRONG_PASSWORD = "Your current password is incorrect."


def has_password(user: User) -> bool:
    return not (user.password_hash or "").startswith("!")


def require_current_password(user: User, current_password: str | None) -> None:
    """Re-authentication for sensitive changes."""
    if not has_password(user):
        raise HTTPException(
            status_code=400,
            detail="Your account signs in with Google only. Set a password first, then try again.",
        )
    if not current_password or not verify_password(current_password, user.password_hash):
        raise HTTPException(status_code=400, detail=WRONG_PASSWORD)


def update_profile(
    db: Session,
    user: User,
    *,
    username: str | None,
    full_name: str | None,
    request: Request | None = None,
) -> User:
    changed = False
    if username is not None and username != user.username:
        assert_unique_username(db, username, exclude_user_id=user.id)
        record_event(db, user, "username_changed", detail=f"@{user.username} → @{username}", request=request)
        user.username = username
        changed = True
    if full_name is not None and full_name != user.full_name:
        record_event(db, user, "profile_updated", detail="Full name changed", request=request)
        user.full_name = full_name
        changed = True
    if changed:
        db.commit()
        db.refresh(user)
    return user


def change_password(
    db: Session,
    user: User,
    *,
    current_password: str | None,
    new_password: str,
    keep_session_id: str | None,
    request: Request | None = None,
) -> int:
    """Change (or, for Google-only accounts, set) the password.

    Every other session is signed out. Returns how many were signed out.
    """
    setting_first_password = not has_password(user)
    if not setting_first_password:
        require_current_password(user, current_password)
        if verify_password(new_password, user.password_hash):
            raise HTTPException(
                status_code=400, detail="Choose a password different from your current one."
            )
    now = datetime.now(timezone.utc)
    user.password_hash = hash_password(new_password)
    user.password_changed_at = now
    # Outstanding reset links would let someone undo this change
    db.query(PasswordResetToken).filter(
        PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None)
    ).update({PasswordResetToken.used_at: now}, synchronize_session=False)
    q = db.query(AuthSession).filter(
        AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)
    )
    if keep_session_id:
        q = q.filter(AuthSession.id != keep_session_id)
    signed_out = q.update({AuthSession.revoked_at: now}, synchronize_session=False)
    record_event(
        db, user, "password_set" if setting_first_password else "password_changed", request=request
    )
    db.commit()
    db.refresh(user)
    app_name = get_settings().app_name
    notify(
        user.email,
        f"Your {app_name} password was {'set' if setting_first_password else 'changed'}",
        f"The password of your {app_name} account was just "
        f"{'set' if setting_first_password else 'changed'}. "
        "If this wasn't you, use “Forgot password” right away to take the account back.",
    )
    logger.info("Password %s for user %s", "set" if setting_first_password else "changed", user.id)
    return int(signed_out or 0)
