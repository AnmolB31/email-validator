"""Delivery results: which addresses a customer's own mail reached or bounced from.

Revision ID: 20261213_0017
Revises: 20261212_0016
Create Date: 2026-12-13
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "20261213_0017"
down_revision: Union[str, None] = "20261212_0016"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS delivery_results (
            id SERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            email_blind_index VARCHAR(64) NOT NULL,
            outcome VARCHAR(16) NOT NULL,
            occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT uq_delivery_results_user_email UNIQUE (user_id, email_blind_index),
            CONSTRAINT ck_delivery_results_outcome CHECK (outcome IN ('delivered', 'hard_bounce'))
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_delivery_results_blind_index ON delivery_results (email_blind_index)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS delivery_results")
