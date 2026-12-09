"""Login security: two-step sign-in columns on users, and the failed sign-in counters.

Revision ID: 20261210_0014
Revises: 20261209_0013
Create Date: 2026-12-10
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "20261210_0014"
down_revision: Union[str, None] = "20261209_0013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# IF NOT EXISTS: a fresh database may already have them (0003 creates missing tables from the models)
def upgrade() -> None:
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS mfa_secret TEXT")
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS mfa_enabled_at TIMESTAMP WITH TIME ZONE")
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS mfa_last_step INTEGER")
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS mfa_recovery_codes TEXT")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS login_throttles (
            key VARCHAR(64) PRIMARY KEY,
            failures INTEGER NOT NULL DEFAULT 0,
            window_started_at TIMESTAMP WITH TIME ZONE NOT NULL,
            locked_until TIMESTAMP WITH TIME ZONE
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS login_throttles")
    for column in ("mfa_recovery_codes", "mfa_last_step", "mfa_enabled_at", "mfa_secret"):
        op.execute(f"ALTER TABLE users DROP COLUMN IF EXISTS {column}")
