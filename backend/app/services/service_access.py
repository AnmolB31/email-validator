"""Per-user product service grants. Admins are providers — they do not consume services."""

from __future__ import annotations

import json
from typing import Any

from fastapi import HTTPException, status

from app.models import User

# Keys used by product APIs / UI. Admin toggles these per customer account.
SERVICE_CATALOG: list[dict[str, str]] = [
    {"id": "verify", "name": "Email Validation", "group": "clean"},
    {"id": "bulk", "name": "Bulk Verification", "group": "clean"},
    {"id": "scoring", "name": "Email Scoring", "group": "clean"},
    {"id": "finder", "name": "Email Finder", "group": "clean"},
    {"id": "activity", "name": "Email Activity", "group": "clean"},
    {"id": "warmup", "name": "Email Warmup", "group": "reputation"},
    {"id": "placement", "name": "Inbox Placement", "group": "reputation"},
    {"id": "server_test", "name": "Server Testing", "group": "reputation"},
    {"id": "blacklist", "name": "Blacklist Monitoring", "group": "health"},
    {"id": "dmarc", "name": "DMARC Monitor", "group": "health"},
    {"id": "deliverability", "name": "Deliverability Dashboard", "group": "health"},
]

SERVICE_IDS: tuple[str, ...] = tuple(item["id"] for item in SERVICE_CATALOG)


def default_grants() -> dict[str, bool]:
    return {sid: True for sid in SERVICE_IDS}


def parse_grants(raw: str | None) -> dict[str, bool]:
    grants = default_grants()
    if not raw:
        return grants
    try:
        data = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return grants
    if not isinstance(data, dict):
        return grants
    for sid in SERVICE_IDS:
        if sid in data:
            grants[sid] = bool(data[sid])
    return grants


def serialize_grants(grants: dict[str, Any]) -> str:
    normalized = default_grants()
    for sid in SERVICE_IDS:
        if sid in grants:
            normalized[sid] = bool(grants[sid])
    return json.dumps(normalized, separators=(",", ":"))


def get_user_grants(user: User) -> dict[str, bool]:
    return parse_grants(getattr(user, "service_grants", None))


def set_user_grants(user: User, grants: dict[str, Any]) -> dict[str, bool]:
    normalized = parse_grants(serialize_grants(grants))
    user.service_grants = serialize_grants(normalized)
    return normalized


def assert_not_admin_consumer(user: User) -> None:
    if user.role == "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Admins are service providers and cannot use product services. "
                "Use the admin console to manage users, plans, and grants."
            ),
        )


def assert_service_allowed(user: User, service_key: str) -> None:
    assert_not_admin_consumer(user)
    if service_key not in SERVICE_IDS:
        raise HTTPException(status_code=400, detail=f"Unknown service: {service_key}")
    grants = get_user_grants(user)
    if not grants.get(service_key, False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Service '{service_key}' is not enabled for your account. "
                "Ask your provider (admin) to grant access."
            ),
        )
