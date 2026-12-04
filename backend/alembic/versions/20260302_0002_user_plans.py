"""Add user plan + plan_period_start for named subscription plans.

Revision ID: 20260302_0002
Revises: 20241202_0001
Create Date: 2026-03-02
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20260302_0002"
down_revision: Union[str, None] = "20241202_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # users table may already exist from app create_all / later migrations
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "users" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("users")}
    if "plan" not in cols:
        op.add_column(
            "users",
            sa.Column("plan", sa.String(length=32), nullable=False, server_default="free"),
        )
    if "plan_period_start" not in cols:
        op.add_column(
            "users",
            sa.Column("plan_period_start", sa.DateTime(timezone=True), nullable=True),
        )
    if "service_grants" not in cols:
        op.add_column("users", sa.Column("service_grants", sa.Text(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "users" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("users")}
    if "service_grants" in cols:
        op.drop_column("users", "service_grants")
    if "plan_period_start" in cols:
        op.drop_column("users", "plan_period_start")
    if "plan" in cols:
        op.drop_column("users", "plan")
