"""Per-user security history: sign-up, verification, email / password changes."""

from __future__ import annotations

from fastapi import Request
from sqlalchemy.orm import Session

from app.models import AccountEvent, User
from app.services.request_meta import client_meta


def mask_email(email: str) -> str:
    """a***@gmail.com — enough to recognise, not enough to harvest."""
    local, _, domain = (email or "").partition("@")
    if not domain:
        return "***"
    return f"{local[:1]}***@{domain}"


def record_event(
    db: Session,
    user: User,
    event_type: str,
    *,
    detail: str | None = None,
    request: Request | None = None,
) -> None:
    """Add an event to the session; the caller's commit saves it."""
    ip, ua = client_meta(request)
    db.add(
        AccountEvent(
            user_id=user.id,
            event_type=event_type,
            detail=(detail or None) and detail[:255],
            ip_address=ip,
            user_agent=ua,
        )
    )


def recent_events(db: Session, user: User, *, limit: int = 20) -> list[AccountEvent]:
    return (
        db.query(AccountEvent)
        .filter(AccountEvent.user_id == user.id)
        .order_by(AccountEvent.created_at.desc(), AccountEvent.id.desc())
        .limit(limit)
        .all()
    )
