"""Remove checked email addresses that unknown-result refunds saved in credit history.

Revision ID: 20261214_0018
Revises: 20261213_0017
Create Date: 2026-12-14
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "20261214_0018"
down_revision: Union[str, None] = "20261213_0017"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE credit_ledger SET ref_id = NULL WHERE ref_id LIKE '%@%'")


def downgrade() -> None:
    pass  # The addresses are gone on purpose
