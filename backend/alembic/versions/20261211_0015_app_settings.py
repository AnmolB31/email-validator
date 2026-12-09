"""Settings an admin changes in the app (first one: the Free plan's monthly credits).

Revision ID: 20261211_0015
Revises: 20261210_0014
Create Date: 2026-12-11
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "20261211_0015"
down_revision: Union[str, None] = "20261210_0014"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# IF NOT EXISTS: a fresh database may already have it (0003 creates missing tables from the models)
def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS app_settings (
            key VARCHAR(40) PRIMARY KEY,
            value VARCHAR(200) NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
            updated_by INTEGER REFERENCES users (id) ON DELETE SET NULL
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS app_settings")
