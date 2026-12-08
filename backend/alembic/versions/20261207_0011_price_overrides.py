"""Prices an admin sets for plans and packs (Admin → Plans & pricing).

Revision ID: 20261207_0011
Revises: 20261207_0010
Create Date: 2026-12-07
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261207_0011"
down_revision: Union[str, None] = "20261207_0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # A fresh database already has the table: 0003 creates every missing model table.
    if "price_overrides" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "price_overrides",
        sa.Column("item_id", sa.String(40), primary_key=True),
        sa.Column("price_usd", sa.Float(), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.CheckConstraint("price_usd > 0", name="ck_price_overrides_positive"),
    )


def downgrade() -> None:
    op.drop_table("price_overrides")
