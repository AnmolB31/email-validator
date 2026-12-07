"""Add the "scale" plan id.

Plans themselves (credits, prices) live in code (app/services/credits.py) and
settings; the database only restricts which plan ids users.plan may hold.
Existing ids are unchanged, so users on free/starter/growth/business keep
their plan.

Revision ID: 20261206_0007
Revises: 20261205_0006
Create Date: 2026-12-06
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "20261206_0007"
down_revision: Union[str, None] = "20261205_0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_NEW = "plan IN ('free', 'starter', 'growth', 'business', 'scale')"
_OLD = "plan IN ('free', 'starter', 'growth', 'business')"


def upgrade() -> None:
    op.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS ck_users_plan")
    op.execute(f"ALTER TABLE users ADD CONSTRAINT ck_users_plan CHECK ({_NEW})")


def downgrade() -> None:
    # Users on "scale" move to "business" (the closest plan that existed before)
    op.execute("UPDATE users SET plan = 'business' WHERE plan = 'scale'")
    op.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS ck_users_plan")
    op.execute(f"ALTER TABLE users ADD CONSTRAINT ck_users_plan CHECK ({_OLD})")
