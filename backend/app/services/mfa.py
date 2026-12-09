"""Two-step sign-in with an authenticator app (TOTP, RFC 6238) plus one-time recovery codes.

Works with Google Authenticator, Microsoft Authenticator, 1Password, Authy and the like.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import struct
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import jwt
import segno
from fastapi import HTTPException

from app.config import get_settings
from app.models import User
from app.services.privacy import decrypt_text, encrypt_text

STEP_SECONDS = 30
DIGITS = 6
RECOVERY_CODE_COUNT = 10
# How long the password step stays valid while the user fetches their code
CHALLENGE_MINUTES = 5
CHALLENGE_TYPE = "mfa_challenge"


def mfa_enabled(user: User) -> bool:
    return user.mfa_enabled_at is not None and bool(user.mfa_secret)


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _totp(secret: str, step: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % 10**DIGITS
    return f"{number:0{DIGITS}d}"


def matching_step(secret: str, code: str, now: float | None = None) -> int | None:
    """The time step `code` belongs to, allowing one step of clock drift either way."""
    if len(code) != DIGITS or not code.isdigit():
        return None
    current = int((now if now is not None else time.time()) // STEP_SECONDS)
    for step in (current - 1, current, current + 1):
        if hmac.compare_digest(_totp(secret, step), code):
            return step
    return None


def user_secret(user: User) -> str | None:
    return decrypt_text(user.mfa_secret) if user.mfa_secret else None


def set_user_secret(user: User, secret: str | None) -> None:
    user.mfa_secret = encrypt_text(secret) if secret else None


def setup_details(user: User, secret: str) -> tuple[str, str]:
    """(otpauth:// link, QR code of it as an SVG data URI) for the authenticator app."""
    issuer = get_settings().app_name
    uri = (
        f"otpauth://totp/{quote(issuer)}:{quote(user.email)}"
        f"?secret={secret}&issuer={quote(issuer)}&algorithm=SHA1&digits={DIGITS}&period={STEP_SECONDS}"
    )
    qr = segno.make(uri, error="m").svg_data_uri(scale=5, border=2, dark="#111111", light="#ffffff")
    return uri, qr


def _normalize(code: str) -> str:
    return "".join(ch for ch in code if ch.isalnum()).lower()


def _hash_code(code: str) -> str:
    return hashlib.sha256(_normalize(code).encode()).hexdigest()


def new_recovery_codes(user: User) -> list[str]:
    """Replace the user's recovery codes; returns the new ones (shown once, stored hashed)."""
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/l/i look-alikes
    codes = []
    for _ in range(RECOVERY_CODE_COUNT):
        raw = "".join(secrets.choice(alphabet) for _ in range(10))
        codes.append(f"{raw[:5]}-{raw[5:]}")
    user.mfa_recovery_codes = json.dumps([_hash_code(c) for c in codes])
    return codes


def recovery_codes_left(user: User) -> int:
    try:
        return len(json.loads(user.mfa_recovery_codes or "[]"))
    except ValueError:
        return 0


def check_code(user: User, code: str) -> bool:
    """A fresh authenticator code or an unused recovery code. Each works only once;
    the caller commits the change this makes to the user."""
    secret = user_secret(user)
    if not secret:
        return False
    cleaned = _normalize(code)
    if cleaned.isdigit():
        step = matching_step(secret, cleaned)
        if step is None or step <= (user.mfa_last_step or 0):
            return False
        user.mfa_last_step = step
        return True
    try:
        hashes = json.loads(user.mfa_recovery_codes or "[]")
    except ValueError:
        return False
    hashed = _hash_code(cleaned)
    for stored in hashes:
        if hmac.compare_digest(stored, hashed):
            hashes.remove(stored)
            user.mfa_recovery_codes = json.dumps(hashes)
            return True
    return False


def disable(user: User) -> None:
    user.mfa_secret = None
    user.mfa_enabled_at = None
    user.mfa_last_step = None
    user.mfa_recovery_codes = None


def create_challenge(user: User) -> str:
    """Short-lived proof that the password step passed. It is not a session token: it
    has no session id, so get_current_user refuses it everywhere else."""
    s = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "typ": CHALLENGE_TYPE,
        # Changing the password or the MFA setup voids challenges issued before
        "fp": hashlib.sha256(f"{user.password_hash}|{user.mfa_secret}".encode()).hexdigest()[:16],
        "iat": now,
        "exp": now + timedelta(minutes=CHALLENGE_MINUTES),
    }
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm)


EXPIRED = "This sign-in step has expired. Please sign in again."


def read_challenge(token: str) -> tuple[int, str]:
    """(user id, fingerprint) from a challenge token, or 401."""
    s = get_settings()
    try:
        payload = jwt.decode(token, s.jwt_secret, algorithms=[s.jwt_algorithm])
        if payload.get("typ") != CHALLENGE_TYPE:
            raise ValueError
        return int(payload["sub"]), str(payload.get("fp") or "")
    except (jwt.InvalidTokenError, ValueError, KeyError, TypeError):
        raise HTTPException(status_code=401, detail=EXPIRED) from None


def challenge_matches(user: User, fingerprint: str) -> bool:
    expected = hashlib.sha256(f"{user.password_hash}|{user.mfa_secret}".encode()).hexdigest()[:16]
    return hmac.compare_digest(expected, fingerprint)
