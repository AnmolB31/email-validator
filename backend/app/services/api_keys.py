"""API keys: `vm_live_<random>`; only the SHA-256 hash is stored."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import ApiKey, User

KEY_PREFIX = "vm_live_"
MAX_ACTIVE_KEYS = 10


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def generate_key() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(32)


def looks_like_api_key(value: str | None) -> bool:
    return bool(value) and str(value).startswith(KEY_PREFIX)


def create_api_key(db: Session, user: User, name: str) -> tuple[ApiKey, str]:
    raw = generate_key()
    row = ApiKey(
        user_id=user.id,
        name=(name or "API key").strip()[:80] or "API key",
        prefix=raw[: len(KEY_PREFIX) + 6],
        key_hash=hash_key(raw),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row, raw


def authenticate_api_key(db: Session, raw: str) -> User | None:
    if not looks_like_api_key(raw):
        return None
    row = (
        db.query(ApiKey)
        .filter(ApiKey.key_hash == hash_key(raw), ApiKey.revoked_at.is_(None))
        .first()
    )
    if row is None:
        return None
    user = db.query(User).filter(User.id == row.user_id).first()
    if user is None or not user.is_active:
        return None
    now = datetime.now(timezone.utc)
    last = row.last_used_at
    if last is not None and last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    # Avoid a DB write on every request
    if last is None or now - last > timedelta(minutes=5):
        row.last_used_at = now
        db.commit()
    return user
