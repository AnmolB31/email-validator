"""Newsletter unsubscribe: remember who opted out, so they are never mailed again.

Revision ID: 20261212_0016
Revises: 20261211_0015
Create Date: 2026-12-12
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "20261212_0016"
down_revision: Union[str, None] = "20261211_0015"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE newsletter_subscribers ADD COLUMN IF NOT EXISTS unsubscribed_at TIMESTAMP WITH TIME ZONE"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE newsletter_subscribers DROP COLUMN IF EXISTS unsubscribed_at")
