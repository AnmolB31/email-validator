"""Indexes that let the dashboard, history and admin pages read from the index alone.

Two of them replace single-column indexes they cover, so inserts stay as fast as before.

Revision ID: 20261209_0013
Revises: 20261208_0012
Create Date: 2026-12-09
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "20261209_0013"
down_revision: Union[str, None] = "20261208_0012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# IF NOT EXISTS: a fresh database may already have them (0003 creates missing tables from the models)
NEW = (
    ("ix_verifications_created_status", "verifications", "created_at, status"),
    ("ix_verifications_user_status_created", "verifications", "user_id, status, created_at"),
    ("ix_verifications_user_blind_index", "verifications", "user_id, email_blind_index"),
    ("ix_users_created_at", "users", "created_at"),
)
REPLACED = (
    ("ix_verifications_created_at", "verifications", "created_at"),
    ("ix_verifications_email_blind_index", "verifications", "email_blind_index"),
)


def upgrade() -> None:
    for name, table, columns in NEW:
        op.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({columns})")
    for name, _, _ in REPLACED:
        op.execute(f"DROP INDEX IF EXISTS {name}")


def downgrade() -> None:
    for name, table, columns in REPLACED:
        op.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({columns})")
    for name, _, _ in NEW:
        op.execute(f"DROP INDEX IF EXISTS {name}")
