"""Throttling of failed sign-ins: CAPTCHA after a few failures, then a short pause.

Temporary, never permanent (OWASP): a pause ends on its own, so an attacker can't lock
someone out for good, and a correct password during the pause is refused too, so
guessing gains nothing. Counters live in the database, so every API worker shares them.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import LoginThrottle


@dataclass
class Guard:
    locked_seconds: int = 0
    captcha_required: bool = False


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _key(kind: str, value: str) -> str:
    return hashlib.sha256(f"{kind}:{value.strip().lower()}".encode()).hexdigest()


def _current(db: Session, key: str, now: datetime) -> LoginThrottle | None:
    """The row, or None once its window (and any pause) has run out."""
    row = db.get(LoginThrottle, key)
    if row is None:
        return None
    window = timedelta(minutes=get_settings().login_window_minutes)
    if row.locked_until is not None:
        if _aware(row.locked_until) > now:
            return row
    elif _aware(row.window_started_at) + window > now:
        return row
    db.delete(row)
    db.flush()
    return None


def check(db: Session, email: str, ip: str | None) -> Guard:
    """Before checking the password: is this email paused, or must the CAPTCHA be passed?"""
    s = get_settings()
    now = datetime.now(timezone.utc)
    guard = Guard()
    row = _current(db, _key("email", email), now)
    if row is not None:
        if row.locked_until is not None:
            guard.locked_seconds = max(1, int((_aware(row.locked_until) - now).total_seconds()))
        guard.captcha_required = row.failures >= s.login_captcha_after
    if ip:
        ip_row = _current(db, _key("ip", ip), now)
        if ip_row is not None and ip_row.failures >= s.login_ip_captcha_after:
            guard.captcha_required = True
    db.commit()
    return guard


def _bump(db: Session, key: str, now: datetime, lock_after: int | None) -> int:
    row = _current(db, key, now)
    if row is None:
        row = LoginThrottle(key=key, failures=0, window_started_at=now)
        db.add(row)
    row.failures += 1
    if lock_after is not None and row.failures >= lock_after:
        row.locked_until = now + timedelta(minutes=get_settings().login_lock_minutes)
    return row.failures


def record_failure(db: Session, email: str, ip: str | None) -> Guard:
    """After a wrong password: count it. Returns what the next attempt will need."""
    s = get_settings()
    now = datetime.now(timezone.utc)
    failures = _bump(db, _key("email", email), now, s.login_lock_after)
    ip_failures = _bump(db, _key("ip", ip), now, None) if ip else 0
    db.commit()
    locked = failures >= s.login_lock_after
    return Guard(
        locked_seconds=s.login_lock_minutes * 60 if locked else 0,
        captcha_required=failures >= s.login_captcha_after or ip_failures >= s.login_ip_captcha_after,
    )


def clear(db: Session, email: str) -> None:
    """After a successful sign-in. The IP count is kept: one good account doesn't
    excuse failures against many others from the same address."""
    row = db.get(LoginThrottle, _key("email", email))
    if row is not None:
        db.delete(row)
        db.commit()


# Two-step codes: 5 wrong codes pause that account's challenge for login_lock_minutes
MFA_LOCK_AFTER = 5


def mfa_locked_seconds(db: Session, user_id: int) -> int:
    now = datetime.now(timezone.utc)
    row = _current(db, _key("mfa", str(user_id)), now)
    db.commit()
    if row is None or row.locked_until is None:
        return 0
    return max(1, int((_aware(row.locked_until) - now).total_seconds()))


def record_mfa_failure(db: Session, user_id: int) -> None:
    _bump(db, _key("mfa", str(user_id)), datetime.now(timezone.utc), MFA_LOCK_AFTER)
    db.commit()


def clear_mfa(db: Session, user_id: int) -> None:
    row = db.get(LoginThrottle, _key("mfa", str(user_id)))
    if row is not None:
        db.delete(row)
        db.commit()


def wait_message(seconds: int) -> str:
    minutes = max(1, -(-seconds // 60))
    return (
        f"Too many failed attempts. For your security, sign-in is paused for "
        f"{minutes} minute{'s' if minutes != 1 else ''}. You can reset your password meanwhile."
    )
