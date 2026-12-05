"""Email verification at sign-up.

Existing accounts are marked verified (they predate the feature); only new
email/password sign-ups have to click a link. Idempotent: on a fresh database
migration 0003 already creates these objects from the current models.

Revision ID: 20261205_0005
Revises: 20261205_0004
Create Date: 2026-12-05
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261205_0005"
down_revision: Union[str, None] = "20261205_0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    cols = {c["name"] for c in insp.get_columns("users")}
    if "email_verified_at" not in cols:
        op.add_column(
            "users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True)
        )
        # Only when the column is new: grandfather the accounts that already exist
        op.execute(
            "UPDATE users SET email_verified_at = created_at WHERE email_verified_at IS NULL"
        )

    if "email_verification_tokens" not in insp.get_table_names():
        op.create_table(
            "email_verification_tokens",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("email", sa.String(length=320), nullable=False),
            sa.Column("token_hash", sa.String(length=64), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index(
            "ix_email_verification_tokens_token_hash",
            "email_verification_tokens",
            ["token_hash"],
            unique=True,
        )
        op.create_index(
            "ix_email_verification_tokens_user_id", "email_verification_tokens", ["user_id"]
        )


def downgrade() -> None:
    op.drop_table("email_verification_tokens")
    op.drop_column("users", "email_verified_at")
