"""Complete the production schema.

Earlier migrations only created bulk_jobs and verifications; users, sessions,
credits, engagement events and deleted-user archive were only ever created by
SQLite's create_all. A fresh PostgreSQL database therefore could not sign up a
user. This migration creates every missing table and column (idempotent), and
adds API keys, allow/block lists and bulk callback URLs.

Revision ID: 20261204_0003
Revises: 20260302_0002
Create Date: 2026-12-04
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261204_0003"
down_revision: Union[str, None] = "20260302_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (table, column, type) that older databases may be missing
_COLUMNS = [
    ("users", "username", sa.String(length=30), "''"),
    ("users", "plan", sa.String(length=32), "'free'"),
    ("users", "plan_period_start", sa.DateTime(timezone=True), None),
    ("users", "service_grants", sa.Text(), None),
    ("verifications", "user_id", sa.Integer(), None),
    ("verifications", "email_blind_index", sa.String(length=64), None),
    ("bulk_jobs", "user_id", sa.Integer(), None),
    ("bulk_jobs", "callback_url", sa.String(length=500), None),
]


def upgrade() -> None:
    bind = op.get_bind()
    from app import models  # noqa: F401  (registers all tables)
    from app.database import Base

    insp = sa.inspect(bind)
    existing = set(insp.get_table_names())
    missing = [t for name, t in Base.metadata.tables.items() if name not in existing]
    if missing:
        Base.metadata.create_all(bind=bind, tables=missing, checkfirst=True)

    insp = sa.inspect(bind)
    for table, column, col_type, default in _COLUMNS:
        if table not in insp.get_table_names():
            continue
        cols = {c["name"] for c in insp.get_columns(table)}
        if column not in cols:
            kwargs = {"nullable": True}
            if default is not None:
                kwargs["server_default"] = sa.text(default)
            op.add_column(table, sa.Column(column, col_type, **kwargs))

    # The app stores encrypted text ("enc:v1:…") in these columns. The first
    # migration made them VARCHAR(320)/JSONB, which rejects or truncates it.
    if bind.dialect.name == "postgresql":
        types = {c["name"]: str(c["type"]).upper() for c in sa.inspect(bind).get_columns("verifications")}
        for column in ("original_email", "normalized_email", "reason"):
            if types.get(column, "TEXT") != "TEXT":
                op.alter_column("verifications", column, type_=sa.Text())
        if types.get("details", "TEXT") != "TEXT":
            op.alter_column(
                "verifications", "details", type_=sa.Text(), postgresql_using="details::text"
            )

    insp = sa.inspect(bind)
    idx = {i["name"] for i in insp.get_indexes("verifications")}
    if "ix_verifications_email_blind_index" not in idx:
        op.create_index(
            "ix_verifications_email_blind_index", "verifications", ["email_blind_index"]
        )


def downgrade() -> None:
    for table in ("address_rules", "api_keys"):
        op.drop_table(table)
    op.drop_column("bulk_jobs", "callback_url")
