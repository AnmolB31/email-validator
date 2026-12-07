"""Plan history on users, for revenue metrics (MRR, churn, conversion).

- users.plan_billing: "monthly" or "annual"
- users.paid_since: start of the current (or last) paid subscription
- users.plan_cancelled_at: when the paid plan was cancelled; the 90-day grace period for
  unused subscription credits now counts from here, so credit_wallets.plan_expires_at
  (from 0009) is folded into it and dropped.

Revision ID: 20261207_0010
Revises: 20261207_0009
Create Date: 2026-12-07
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261207_0010"
down_revision: Union[str, None] = "20261207_0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

GRACE = "interval '90 days'"  # PLAN_CANCEL_GRACE_DAYS when 0009 shipped


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    # A fresh database already has them: 0003 creates the tables from the current models.
    existing = _columns("users")
    for column in (
        sa.Column("plan_billing", sa.String(8), nullable=False, server_default="monthly"),
        sa.Column("paid_since", sa.DateTime(timezone=True), nullable=True),
        sa.Column("plan_cancelled_at", sa.DateTime(timezone=True), nullable=True),
    ):
        if column.name not in existing:
            op.add_column("users", column)

    if "plan_expires_at" in _columns("credit_wallets"):
        op.execute(
            f"""
            UPDATE users SET plan_cancelled_at = w.plan_expires_at - {GRACE}
            FROM credit_wallets w
            WHERE w.user_id = users.id AND w.plan_expires_at IS NOT NULL
            """
        )
        op.drop_column("credit_wallets", "plan_expires_at")


def downgrade() -> None:
    op.add_column(
        "credit_wallets", sa.Column("plan_expires_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute(
        f"""
        UPDATE credit_wallets SET plan_expires_at = u.plan_cancelled_at + {GRACE}
        FROM users u
        WHERE u.id = credit_wallets.user_id AND u.plan_cancelled_at IS NOT NULL
          AND credit_wallets.plan_balance > 0
        """
    )
    for name in ("plan_cancelled_at", "paid_since", "plan_billing"):
        op.drop_column("users", name)
