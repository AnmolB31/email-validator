"""Account field validation — username, email, password (market-standard)."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import User

USERNAME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9._-]{2,29}$")
FULL_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9\s'.-]{0,118}[A-Za-z0-9.]$")
_COMMON_PASSWORDS_FILE = Path(__file__).resolve().parent.parent / "data" / "common_passwords.txt"


@lru_cache(maxsize=1)
def _common_passwords() -> frozenset[str]:
    lines = _COMMON_PASSWORDS_FILE.read_text(encoding="utf-8").splitlines()
    return frozenset(line.strip() for line in lines if line.strip() and not line.startswith("#"))


def _is_sequence(text: str) -> bool:
    """"abcdefgh", "98765432": every character one step from the last."""
    steps = {ord(b) - ord(a) for a, b in zip(text, text[1:])}
    return len(steps) == 1 and steps <= {1, -1}


def normalize_email(email: str) -> str:
    return email.strip().lower()


def normalize_username(username: str) -> str:
    return username.strip().lower()


def validate_username(username: str) -> str:
    cleaned = username.strip()
    if not cleaned:
        raise ValueError("Username is required")
    if len(cleaned) < 3 or len(cleaned) > 30:
        raise ValueError("Username must be 3–30 characters")
    if not USERNAME_RE.match(cleaned):
        raise ValueError(
            "Username must start with a letter and use only letters, numbers, "
            "dots, underscores, or hyphens"
        )
    return normalize_username(cleaned)


def validate_full_name(full_name: str) -> str:
    cleaned = " ".join(full_name.strip().split())
    if len(cleaned) < 2 or len(cleaned) > 120:
        raise ValueError("Full name must be 2–120 characters")
    if not FULL_NAME_RE.match(cleaned):
        raise ValueError(
            "Full name may only contain letters, numbers, spaces, apostrophes, dots, and hyphens"
        )
    return cleaned


def validate_email_address_value(email: str) -> str:
    cleaned = normalize_email(email)
    if not cleaned or "@" not in cleaned or "." not in cleaned.split("@")[-1]:
        raise ValueError("Enter a valid email address")
    if len(cleaned) > 320:
        raise ValueError("Email is too long")
    local, _, domain = cleaned.partition("@")
    if not local or not domain or " " in cleaned:
        raise ValueError("Enter a valid email address")
    return cleaned


def validate_password(password: str) -> str:
    """NIST SP 800-63B: length matters, forced character mixes don't. Any characters
    (spaces and emoji included) are allowed; common and guessable passwords are not."""
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters")
    if len(password) > 128:
        raise ValueError("Password must be at most 128 characters")
    lowered = password.lower()
    base = re.sub(r"[\d\W_]+$", "", lowered)  # "Sunshine2024!" -> "sunshine"
    if (
        lowered in _common_passwords()
        or base in _common_passwords()
        or len(set(lowered)) <= 2
        or _is_sequence(lowered)
    ):
        raise ValueError("This password is too common or easy to guess — choose a less predictable one")
    return password


def assert_unique_username(db: Session, username: str, *, exclude_user_id: int | None = None) -> None:
    # Usernames are stored lower-case, so this uses the uq_users_username index
    q = db.query(User).filter(User.username == normalize_username(username))
    if exclude_user_id is not None:
        q = q.filter(User.id != exclude_user_id)
    if q.first():
        raise HTTPException(status_code=400, detail="Username is already taken")


def assert_unique_email(db: Session, email: str, *, exclude_user_id: int | None = None) -> None:
    # Emails are stored lower-case, so this uses the uq_users_email index
    q = db.query(User).filter(User.email == normalize_email(email))
    if exclude_user_id is not None:
        q = q.filter(User.id != exclude_user_id)
    if q.first():
        raise HTTPException(status_code=400, detail="Email is already registered")



def generate_unique_username(db: Session, seed: str, *, fallback: str = "user") -> str:
    """Username from an email local part / name: valid, unique, 3–30 chars."""
    base = "".join(
        ch for ch in (seed or "").lower() if ch.isascii() and (ch.isalnum() or ch in "._-")
    )
    base = base.strip("._-")
    if not base or not base[0].isalpha():
        base = f"{fallback}{base}" if base else fallback
    base = base[:24]
    if len(base) < 3:
        base = (base + "user")[:24]
    candidate = base
    n = 1
    while db.query(User.id).filter(User.username == candidate.lower()).first():
        n += 1
        candidate = f"{base}{n}"[:30]
    return candidate
