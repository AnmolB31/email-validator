"""Password hashing, JWT, and session token helpers."""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.config import get_settings


# Argon2id with OWASP's recommended minimum (19 MiB, 2 passes, 1 lane): about 20 ms
# a hash, memory-hard so GPUs gain little. Older bcrypt hashes still verify and are
# replaced with Argon2id the next time that user signs in.
_hasher = PasswordHasher(time_cost=2, memory_cost=19_456, parallelism=1)
_dummy_hash: str | None = None


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        if password_hash.startswith("$argon2"):
            return _hasher.verify(password_hash, password)
        if password_hash.startswith("$2"):
            return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except (VerificationError, InvalidHashError, ValueError, TypeError):
        pass
    return False


def password_needs_rehash(password_hash: str) -> bool:
    """True for bcrypt hashes and Argon2 hashes made with older settings."""
    if not password_hash.startswith("$argon2"):
        return not password_hash.startswith("!")  # "!…" = no password (Google-only)
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def burn_password_check(password: str) -> None:
    """Spend the same time as a real check, so an unknown email answers as slowly as a known one."""
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = _hasher.hash(secrets.token_urlsafe(16))
    verify_password(password, _dummy_hash)


def new_session_ids() -> tuple[str, str]:
    """Return (session_id, jti) — unique per login so sessions never collide."""
    return str(uuid.uuid4()), secrets.token_urlsafe(24)


def create_access_token(
    *,
    user_id: int,
    email: str,
    role: str,
    session_id: str,
    jti: str,
) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "email": email,
        "role": role,
        "sid": session_id,
        "jti": jti,
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    settings = get_settings()
    return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
