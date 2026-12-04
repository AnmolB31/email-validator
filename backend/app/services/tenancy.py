"""Strict per-user data isolation helpers."""

from __future__ import annotations

from sqlalchemy.orm import Query

from app.config import get_settings
from app.models import User


def apply_owner_scope(query: Query, user: User, owner_column) -> Query:
    """Always scope to the current user unless admin bypass is explicitly enabled.

    Privacy default: even admins only see their own verification/bulk rows.
    Set PRIVACY_ADMIN_CAN_VIEW_ALL=true only for break-glass support.
    """
    settings = get_settings()
    if user.role == "admin" and settings.privacy_admin_can_view_all:
        return query
    return query.filter(owner_column == user.id)


def assert_owner_or_admin(user: User, owner_id: int | None) -> bool:
    settings = get_settings()
    if owner_id == user.id:
        return True
    if user.role == "admin" and settings.privacy_admin_can_view_all:
        return True
    return False
