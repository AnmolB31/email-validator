"""Enterprise "Contact team" requests.

Revision ID: 20261206_0008
Revises: 20261206_0007
Create Date: 2026-12-06
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261206_0008"
down_revision: Union[str, None] = "20261206_0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_VOLUMES = "monthly_volume IN ('2.25M-5M', '5M-10M', '10M-25M', '25M+', 'not_sure')"


def upgrade() -> None:
    # A fresh database already has the table: 0003 creates every missing model table.
    if "enterprise_inquiries" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "enterprise_inquiries",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("company", sa.String(160), nullable=False),
        sa.Column("monthly_volume", sa.String(16), nullable=False),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(_VOLUMES, name="ck_enterprise_inquiries_volume"),
    )
    op.create_index(
        "ix_enterprise_inquiries_user_created", "enterprise_inquiries", ["user_id", "created_at"]
    )
    op.create_index("ix_enterprise_inquiries_created", "enterprise_inquiries", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_enterprise_inquiries_created", table_name="enterprise_inquiries")
    op.drop_index("ix_enterprise_inquiries_user_created", table_name="enterprise_inquiries")
    op.drop_table("enterprise_inquiries")
