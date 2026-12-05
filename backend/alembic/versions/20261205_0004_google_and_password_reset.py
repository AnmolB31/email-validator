"""Google sign-in link and password reset tokens.

Idempotent: on a fresh database migration 0003 already creates these from the
current models.

Revision ID: 20261205_0004
Revises: 20261204_0003
Create Date: 2026-12-05
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261205_0004"
down_revision: Union[str, None] = "20261204_0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    cols = {c["name"] for c in insp.get_columns("users")}
    if "google_sub" not in cols:
        op.add_column("users", sa.Column("google_sub", sa.String(length=255), nullable=True))
    insp = sa.inspect(bind)
    unique_cols = {tuple(u["column_names"]) for u in insp.get_unique_constraints("users")}
    unique_idx = {
        tuple(i["column_names"]) for i in insp.get_indexes("users") if i.get("unique")
    }
    if ("google_sub",) not in unique_cols | unique_idx:
        op.create_index("uq_users_google_sub", "users", ["google_sub"], unique=True)

    if "password_reset_tokens" not in insp.get_table_names():
        op.create_table(
            "password_reset_tokens",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("token_hash", sa.String(length=64), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("requested_ip", sa.String(length=64), nullable=True),
        )
        op.create_index(
            "ix_password_reset_tokens_token_hash",
            "password_reset_tokens",
            ["token_hash"],
            unique=True,
        )
        op.create_index(
            "ix_password_reset_tokens_user_id", "password_reset_tokens", ["user_id"]
        )


def downgrade() -> None:
    op.drop_table("password_reset_tokens")
    # Dropping the column also drops its unique index / constraint
    op.drop_column("users", "google_sub")
