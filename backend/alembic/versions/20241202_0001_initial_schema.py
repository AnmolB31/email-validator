"""Initial professional schema for Vali-Mail (PostgreSQL-first).

Revision ID: 20241202_0001
Revises:
Create Date: 2024-12-02
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20241202_0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "bulk_jobs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("valid_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("invalid_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("risky_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unknown_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("result_filename", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed', 'cancelled')",
            name="ck_bulk_jobs_status",
        ),
    )
    op.create_index("ix_bulk_jobs_status", "bulk_jobs", ["status"])
    op.create_index("ix_bulk_jobs_status_created", "bulk_jobs", ["status", "created_at"])

    details_type = sa.JSON()
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        details_type = postgresql.JSONB()

    op.create_table(
        "verifications",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("original_email", sa.String(length=320), nullable=False),
        sa.Column("normalized_email", sa.String(length=320), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("risk", sa.String(length=32), nullable=False, server_default="unknown"),
        sa.Column("syntax_valid", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("domain_valid", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("mx_valid", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("disposable", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("role_based", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("smtp_status", sa.String(length=32), nullable=False, server_default="unknown"),
        sa.Column("catch_all", sa.Boolean(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("details", details_type, nullable=True),
        sa.Column("bulk_job_id", sa.String(length=36), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["bulk_job_id"],
            ["bulk_jobs.id"],
            name="fk_verifications_bulk_job_id",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "status IN ('valid', 'invalid', 'risky', 'unknown')",
            name="ck_verifications_status",
        ),
        sa.CheckConstraint(
            "risk IN ('low', 'medium', 'high', 'unknown')",
            name="ck_verifications_risk",
        ),
        sa.CheckConstraint(
            "score >= 0 AND score <= 100",
            name="ck_verifications_score_range",
        ),
    )
    op.create_index("ix_verifications_original_email", "verifications", ["original_email"])
    op.create_index("ix_verifications_normalized_email", "verifications", ["normalized_email"])
    op.create_index("ix_verifications_status", "verifications", ["status"])
    op.create_index("ix_verifications_bulk_job_id", "verifications", ["bulk_job_id"])
    op.create_index("ix_verifications_created_at", "verifications", ["created_at"])
    op.create_index(
        "ix_verifications_status_created",
        "verifications",
        ["status", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_verifications_status_created", table_name="verifications")
    op.drop_index("ix_verifications_created_at", table_name="verifications")
    op.drop_index("ix_verifications_bulk_job_id", table_name="verifications")
    op.drop_index("ix_verifications_status", table_name="verifications")
    op.drop_index("ix_verifications_normalized_email", table_name="verifications")
    op.drop_index("ix_verifications_original_email", table_name="verifications")
    op.drop_table("verifications")

    op.drop_index("ix_bulk_jobs_status_created", table_name="bulk_jobs")
    op.drop_index("ix_bulk_jobs_status", table_name="bulk_jobs")
    op.drop_table("bulk_jobs")
