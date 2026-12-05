"""Account settings: email change, account history, leaner indexes.

* users: password_changed_at, last_login_at, updated_at
* email_verification_tokens: purpose ('signup' | 'email_change'), requested_ip
* account_events: per-user security history
* Indexes: composite (user_id, created_at) indexes that match the app's
  queries replace single-column ones; indexes duplicated by a unique
  constraint are dropped.

Idempotent: on a fresh database migration 0003 already creates these objects
from the current models.

Revision ID: 20261205_0006
Revises: 20261205_0005
Create Date: 2026-12-05
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261205_0006"
down_revision: Union[str, None] = "20261205_0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_EVENT_TYPES = (
    "signup",
    "email_verified",
    "email_change_requested",
    "email_changed",
    "password_changed",
    "password_set",
    "password_reset",
    "username_changed",
    "profile_updated",
    "google_linked",
)


def upgrade() -> None:
    from app.database import apply_index_layout

    bind = op.get_bind()
    insp = sa.inspect(bind)

    user_cols = {c["name"] for c in insp.get_columns("users")}
    for name in ("password_changed_at", "last_login_at", "updated_at"):
        if name not in user_cols:
            op.add_column("users", sa.Column(name, sa.DateTime(timezone=True), nullable=True))

    token_cols = {c["name"] for c in insp.get_columns("email_verification_tokens")}
    if "purpose" not in token_cols:
        op.add_column(
            "email_verification_tokens",
            sa.Column("purpose", sa.String(length=16), nullable=False, server_default="signup"),
        )
    if "requested_ip" not in token_cols:
        op.add_column(
            "email_verification_tokens",
            sa.Column("requested_ip", sa.String(length=64), nullable=True),
        )
    checks = {c["name"] for c in insp.get_check_constraints("email_verification_tokens")}
    if "ck_email_verification_tokens_purpose" not in checks:
        op.create_check_constraint(
            "ck_email_verification_tokens_purpose",
            "email_verification_tokens",
            "purpose IN ('signup', 'email_change')",
        )

    if "account_events" not in insp.get_table_names():
        op.create_table(
            "account_events",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("event_type", sa.String(length=32), nullable=False),
            sa.Column("detail", sa.String(length=255), nullable=True),
            sa.Column("ip_address", sa.String(length=64), nullable=True),
            sa.Column("user_agent", sa.String(length=255), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.CheckConstraint(
                "event_type IN (" + ", ".join(f"'{t}'" for t in _EVENT_TYPES) + ")",
                name="ck_account_events_type",
            ),
        )
        op.create_index(
            "ix_account_events_user_created", "account_events", ["user_id", "created_at"]
        )

    apply_index_layout(bind)


def downgrade() -> None:
    op.create_index("ix_users_email", "users", ["email"])
    op.create_index("ix_users_username", "users", ["username"])
    op.create_index("ix_verifications_user_id", "verifications", ["user_id"])
    op.create_index("ix_verifications_status", "verifications", ["status"])
    op.create_index("ix_bulk_jobs_user_id", "bulk_jobs", ["user_id"])
    op.create_index("ix_bulk_jobs_status", "bulk_jobs", ["status"])
    op.create_index("ix_credit_ledger_user_id", "credit_ledger", ["user_id"])
    op.create_index(
        "ix_engagement_events_email_blind_index", "engagement_events", ["email_blind_index"]
    )
    op.create_index("ix_address_rules_user_id", "address_rules", ["user_id"])
    op.create_index("ix_password_reset_tokens_user_id", "password_reset_tokens", ["user_id"])
    op.create_index(
        "ix_email_verification_tokens_user_id", "email_verification_tokens", ["user_id"]
    )
    for name in (
        "ix_verifications_user_created",
        "ix_bulk_jobs_user_created",
        "ix_credit_ledger_created_at",
        "ix_password_reset_tokens_user_created",
        "ix_email_verification_tokens_user_created",
    ):
        op.drop_index(name)
    op.drop_table("account_events")
    op.drop_constraint("ck_email_verification_tokens_purpose", "email_verification_tokens")
    op.drop_column("email_verification_tokens", "requested_ip")
    op.drop_column("email_verification_tokens", "purpose")
    for name in ("password_changed_at", "last_login_at", "updated_at"):
        op.drop_column("users", name)
