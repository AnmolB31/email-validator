"""Newsletter sign-ups from the landing-page footer.

Revision ID: 20261208_0012
Revises: 20261207_0011
Create Date: 2026-12-08
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261208_0012"
down_revision: Union[str, None] = "20261207_0011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # A fresh database already has the table: 0003 creates every missing model table.
    if "newsletter_subscribers" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "newsletter_subscribers",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_table("newsletter_subscribers")
