"""Track subscription credits in the wallet (roll over; expire 90 days after cancellation).

Existing balances start with plan_balance = 0: credits granted before this
migration are treated like pack credits and never expire.

Revision ID: 20261207_0009
Revises: 20261206_0008
Create Date: 2026-12-07
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261207_0009"
down_revision: Union[str, None] = "20261206_0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COLUMNS = (
    sa.Column("plan_balance", sa.Integer(), nullable=False, server_default="0"),
    sa.Column("plan_refundable", sa.Integer(), nullable=False, server_default="0"),
    sa.Column("plan_expires_at", sa.DateTime(timezone=True), nullable=True),
)


def upgrade() -> None:
    # A fresh database already has them: 0003 creates the wallet table from the current model.
    existing = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("credit_wallets")}
    for column in _COLUMNS:
        if column.name not in existing:
            op.add_column("credit_wallets", column)


def downgrade() -> None:
    for column in reversed(_COLUMNS):
        op.drop_column("credit_wallets", column.name)
