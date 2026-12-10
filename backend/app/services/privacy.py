"""Data privacy: field encryption at rest + blind indexes for lookups.

Validated emails must be readable by the API during a request (DNS/SMTP),
so classic browser-only E2E is incompatible with this product. Instead we
enforce:
  1) unique server-side sessions per login
  2) AES encryption of PII at rest (Fernet)
  3) strict per-user row isolation
  4) TLS in production for encryption in transit
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings

ENC_PREFIX = "enc:v1:"


def _derive_fernet_key(secret: str) -> bytes:
    """Derive a url-safe 32-byte Fernet key from app secrets."""
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


@lru_cache
def _fernet() -> Fernet:
    settings = get_settings()
    material = settings.data_encryption_key or settings.jwt_secret
    return Fernet(_derive_fernet_key(material))


def encrypt_text(value: str | None) -> str | None:
    if value is None:
        return None
    if value.startswith(ENC_PREFIX):
        return value
    token = _fernet().encrypt(value.encode("utf-8")).decode("utf-8")
    return f"{ENC_PREFIX}{token}"


def decrypt_text(value: str | None) -> str | None:
    if value is None:
        return None
    if not value.startswith(ENC_PREFIX):
        # Legacy plaintext row (pre-encryption) — return as-is
        return value
    token = value[len(ENC_PREFIX) :]
    try:
        return _fernet().decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return "[encrypted]"


def encrypt_json(payload: Any) -> str | None:
    if payload is None:
        return None
    return encrypt_text(json.dumps(payload, default=str))


def decrypt_json(value: str | dict | list | None) -> Any:
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return value
    raw = decrypt_text(value)
    if raw is None or raw == "[encrypted]":
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def write_encrypted_file(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(ENC_PREFIX.encode() + _fernet().encrypt(data))
    tmp.replace(path)


def read_encrypted_file(path: Path) -> bytes:
    data = path.read_bytes()
    prefix = ENC_PREFIX.encode()
    if not data.startswith(prefix):
        # Saved before files were encrypted — return as-is
        return data
    return _fernet().decrypt(data[len(prefix) :])


def blind_index(value: str | None) -> str | None:
    """HMAC blind index so we can look up emails without storing plaintext."""
    if not value:
        return None
    settings = get_settings()
    key = (settings.data_encryption_key or settings.jwt_secret).encode("utf-8")
    normalized = value.strip().lower().encode("utf-8")
    return hmac.new(key, normalized, hashlib.sha256).hexdigest()


def user_owns(row_user_id: int | None, user_id: int) -> bool:
    return row_user_id is not None and row_user_id == user_id
