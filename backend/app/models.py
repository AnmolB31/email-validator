"""SQLAlchemy models — privacy-first multi-user schema."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid_str() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("email", name="uq_users_email"),
        UniqueConstraint("username", name="uq_users_username"),
        UniqueConstraint("google_sub", name="uq_users_google_sub"),
        CheckConstraint("role IN ('admin', 'user')", name="ck_users_role"),
        CheckConstraint(
            "plan IN ('free', 'starter', 'growth', 'business', 'scale')",
            name="ck_users_plan",
        ),
        Index("ix_users_role", "role"),
        Index("ix_users_plan", "plan"),
        # Admin user list: newest accounts first
        Index("ix_users_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Always stored lower-case (normalize_email), so equality lookups use uq_users_email
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    username: Mapped[str] = mapped_column(String(30), nullable=False, default="")
    full_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="user")
    plan: Mapped[str] = mapped_column(String(32), nullable=False, default="free")
    plan_period_start: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    # "monthly" or "annual" (annual = 10 × monthly, paid once upfront)
    plan_billing: Mapped[str] = mapped_column(
        String(8), nullable=False, default="monthly", server_default="monthly"
    )
    # Start of the current (or last) paid subscription; set when moving from Free to a paid plan
    paid_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # When the paid plan was cancelled (moved to Free); cleared by a new paid plan
    plan_cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # JSON object of service_id -> bool; null means all default-enabled
    service_grants: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Google account id ("sub" claim) once the user has signed in with Google
    google_sub: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Null = the user has not proven they own this email address yet
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Two-step sign-in (TOTP authenticator app). The secret is encrypted at rest; it is
    # set during setup and only counts once mfa_enabled_at is set.
    mfa_secret: Mapped[str | None] = mapped_column(Text, nullable=True)
    mfa_enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Last 30-second step a code was accepted for: the same code can't be used twice
    mfa_last_step: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # JSON list of SHA-256 hashes of the unused one-time recovery codes
    mfa_recovery_codes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=True
    )

    sessions: Mapped[list[AuthSession]] = relationship(
        "AuthSession",
        back_populates="user",
        passive_deletes=True,
    )
    verifications: Mapped[list[Verification]] = relationship(
        "Verification",
        back_populates="owner",
        passive_deletes=True,
    )
    bulk_jobs: Mapped[list[BulkJob]] = relationship(
        "BulkJob",
        back_populates="owner",
        passive_deletes=True,
    )
    credit_wallet: Mapped[CreditWallet | None] = relationship(
        "CreditWallet",
        back_populates="user",
        uselist=False,
        passive_deletes=True,
    )
    credit_ledger: Mapped[list[CreditLedger]] = relationship(
        "CreditLedger",
        back_populates="user",
        passive_deletes=True,
    )
    api_keys: Mapped[list[ApiKey]] = relationship(
        "ApiKey", back_populates="user", passive_deletes=True
    )
    address_rules: Mapped[list[AddressRule]] = relationship(
        "AddressRule", back_populates="user", passive_deletes=True
    )
    password_reset_tokens: Mapped[list[PasswordResetToken]] = relationship(
        "PasswordResetToken", back_populates="user", passive_deletes=True
    )
    email_verification_tokens: Mapped[list[EmailVerificationToken]] = relationship(
        "EmailVerificationToken", back_populates="user", passive_deletes=True
    )
    account_events: Mapped[list[AccountEvent]] = relationship(
        "AccountEvent", back_populates="user", passive_deletes=True
    )
    enterprise_inquiries: Mapped[list[EnterpriseInquiry]] = relationship(
        "EnterpriseInquiry", back_populates="user", passive_deletes=True
    )


class EngagementEvent(Base):
    """ESP engagement telemetry (opens/clicks/replies) keyed by blind index."""

    __tablename__ = "engagement_events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('open', 'click', 'reply', 'bounce', 'delivered', 'unsubscribe')",
            name="ck_engagement_events_type",
        ),
        Index("ix_engagement_events_blind_occurred", "email_blind_index", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email_blind_index: Mapped[str] = mapped_column(String(64), nullable=False)
    email_ciphertext: Mapped[str | None] = mapped_column(Text, nullable=True)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False, default="webhook")
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        nullable=False,
    )
    meta_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        server_default=func.now(),
        nullable=False,
    )


class CreditWallet(Base):
    __tablename__ = "credit_wallets"
    __table_args__ = (
        CheckConstraint("balance >= 0", name="ck_credit_wallets_balance_nonneg"),
    )

    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    balance: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Subscription (paid plan) credits inside `balance`. They are spent first, roll over
    # while the plan is active, and expire PLAN_CANCEL_GRACE_DAYS after a cancellation.
    # The rest of the balance (packs, grants, refunds of it) never expires.
    plan_balance: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # Subscription credits spent and not refunded yet: a refund goes back to plan_balance up to this
    plan_refundable: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        server_default=func.now(),
        onupdate=_utcnow,
        nullable=False,
    )

    user: Mapped[User] = relationship("User", back_populates="credit_wallet")


class CreditLedger(Base):
    __tablename__ = "credit_ledger"
    __table_args__ = (
        Index("ix_credit_ledger_user_created", "user_id", "created_at"),
        Index("ix_credit_ledger_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    delta: Mapped[int] = mapped_column(Integer, nullable=False)
    balance_after: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    service_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ref_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        server_default=func.now(),
        nullable=False,
    )

    user: Mapped[User] = relationship("User", back_populates="credit_ledger")


class AuthSession(Base):
    """One row per login — distinct session identity for concurrent users."""

    __tablename__ = "auth_sessions"
    __table_args__ = (
        UniqueConstraint("jti", name="uq_auth_sessions_jti"),
        Index("ix_auth_sessions_user_id", "user_id"),
        Index("ix_auth_sessions_expires_at", "expires_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    jti: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        server_default=func.now(),
        nullable=False,
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)

    user: Mapped[User] = relationship("User", back_populates="sessions")


class BulkJob(Base):
    __tablename__ = "bulk_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed', 'cancelled')",
            name="ck_bulk_jobs_status",
        ),
        Index("ix_bulk_jobs_status_created", "status", "created_at"),
        # "my jobs, newest first"
        Index("ix_bulk_jobs_user_created", "user_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    valid_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    invalid_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    risky_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unknown_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    result_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Optional HTTPS URL notified (signed POST) when the job finishes
    callback_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        server_default=func.now(),
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    owner: Mapped[User | None] = relationship("User", back_populates="bulk_jobs")
    verifications: Mapped[list[Verification]] = relationship(
        "Verification",
        back_populates="bulk_job",
        passive_deletes=True,
    )


class Verification(Base):
    __tablename__ = "verifications"
    __table_args__ = (
        CheckConstraint(
            "status IN ('valid', 'invalid', 'risky', 'unknown')",
            name="ck_verifications_status",
        ),
        CheckConstraint(
            "risk IN ('low', 'medium', 'high', 'unknown')",
            name="ck_verifications_risk",
        ),
        CheckConstraint(
            "score >= 0 AND score <= 100",
            name="ck_verifications_score_range",
        ),
        Index("ix_verifications_status_created", "status", "created_at"),
        # Retention purge (created_at) + admin daily chart, counted from the index alone
        Index("ix_verifications_created_status", "created_at", "status"),
        # History / stats: "my verifications, newest first"
        Index("ix_verifications_user_created", "user_id", "created_at"),
        # Dashboard counts per status and the history status filter, from the index alone
        Index("ix_verifications_user_status_created", "user_id", "status", "created_at"),
        # History search: one user's checks of one address
        Index("ix_verifications_user_blind_index", "user_id", "email_blind_index"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
    )
    # Ciphertext at rest (Fernet) — Text so tokens are never truncated
    original_email: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_email: Mapped[str | None] = mapped_column(Text, nullable=True)
    email_blind_index: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    risk: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    syntax_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    domain_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    mx_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    disposable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    role_based: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    smtp_status: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    catch_all: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Encrypted JSON blob stored as text ciphertext
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    bulk_job_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("bulk_jobs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        server_default=func.now(),
        nullable=False,
    )

    owner: Mapped[User | None] = relationship("User", back_populates="verifications")
    bulk_job: Mapped[BulkJob | None] = relationship("BulkJob", back_populates="verifications")


class DeletedUser(Base):
    """Archive of a fully removed account for analytics; anonymous after DATA_RETENTION_DAYS."""

    __tablename__ = "deleted_users"
    __table_args__ = (
        Index("ix_deleted_users_deleted_at", "deleted_at"),
        Index("ix_deleted_users_former_user_id", "former_user_id"),
        Index("ix_deleted_users_email", "email"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    former_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    username: Mapped[str] = mapped_column(String(30), nullable=False, default="")
    full_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="user")
    plan: Mapped[str] = mapped_column(String(32), nullable=False, default="free")
    account_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        server_default=func.now(),
        nullable=False,
    )
    deleted_by_admin_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deleted_by_admin_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    verification_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    bulk_job_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    credits_spent: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    credits_granted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    credits_refunded: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    balance_at_deletion: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # JSON: status_distribution, activity_by_day, credits_by_day, top_services
    metrics_json: Mapped[str | None] = mapped_column(Text, nullable=True)


class ApiKey(Base):
    """Long-lived API keys for server-to-server use. Only a SHA-256 hash is stored."""

    __tablename__ = "api_keys"
    __table_args__ = (Index("ix_api_keys_user_id", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False, default="API key")
    prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now(), nullable=False
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[User] = relationship("User", back_populates="api_keys")


class DeliveryResult(Base):
    """The last known result of real mail a customer sent to an address (blind index only)."""

    __tablename__ = "delivery_results"
    __table_args__ = (
        UniqueConstraint("user_id", "email_blind_index", name="uq_delivery_results_user_email"),
        CheckConstraint("outcome IN ('delivered', 'hard_bounce')", name="ck_delivery_results_outcome"),
        Index("ix_delivery_results_blind_index", "email_blind_index"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    email_blind_index: Mapped[str] = mapped_column(String(64), nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AddressRule(Base):
    """Per-user allow / block list (an email address or a whole domain)."""

    __tablename__ = "address_rules"
    __table_args__ = (
        UniqueConstraint("user_id", "value", name="uq_address_rules_user_value"),
        CheckConstraint("kind IN ('allow', 'block')", name="ck_address_rules_kind"),
        # uq_address_rules_user_value already indexes user_id (leading column)
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    value: Mapped[str] = mapped_column(String(320), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now(), nullable=False
    )

    user: Mapped[User] = relationship("User", back_populates="address_rules")


class PasswordResetToken(Base):
    """Single-use password reset link. Only a SHA-256 hash of the token is stored."""

    __tablename__ = "password_reset_tokens"
    __table_args__ = (
        # Cooldown check: "latest link for this user"
        Index("ix_password_reset_tokens_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    requested_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)

    user: Mapped[User] = relationship("User", back_populates="password_reset_tokens")


EMAIL_TOKEN_PURPOSES = ("signup", "email_change")


class EmailVerificationToken(Base):
    """Single-use email verification link. Only a SHA-256 hash is stored.

    purpose = "signup": confirms the address the account was created with.
    purpose = "email_change": confirms a new address; the account's email only
    changes when this link is opened, so a typo never locks anyone out.
    """

    __tablename__ = "email_verification_tokens"
    __table_args__ = (
        CheckConstraint(
            "purpose IN ('signup', 'email_change')", name="ck_email_verification_tokens_purpose"
        ),
        Index("ix_email_verification_tokens_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    purpose: Mapped[str] = mapped_column(
        String(16), nullable=False, default="signup", server_default="signup"
    )
    # The address the link was sent to: a link only verifies that address
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    requested_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)

    user: Mapped[User] = relationship("User", back_populates="email_verification_tokens")


ACCOUNT_EVENT_TYPES = (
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


class AccountEvent(Base):
    """Per-user security history (what changed, when, from where). Values are never stored."""

    __tablename__ = "account_events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN (" + ", ".join(f"'{t}'" for t in ACCOUNT_EVENT_TYPES) + ")",
            name="ck_account_events_type",
        ),
        Index("ix_account_events_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    # Short human-readable detail, e.g. "a***@gmail.com → b***@gmail.com"
    detail: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now(), nullable=False
    )

    user: Mapped[User] = relationship("User", back_populates="account_events")


ENTERPRISE_VOLUMES = ("2.25M-5M", "5M-10M", "10M-25M", "25M+", "not_sure")


class EnterpriseInquiry(Base):
    """A "Contact team" request from the Enterprise section of the pricing page."""

    __tablename__ = "enterprise_inquiries"
    __table_args__ = (
        CheckConstraint(
            "monthly_volume IN (" + ", ".join(f"'{v}'" for v in ENTERPRISE_VOLUMES) + ")",
            name="ck_enterprise_inquiries_volume",
        ),
        Index("ix_enterprise_inquiries_user_created", "user_id", "created_at"),
        Index("ix_enterprise_inquiries_created", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    company: Mapped[str] = mapped_column(String(160), nullable=False)
    monthly_volume: Mapped[str] = mapped_column(String(16), nullable=False)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now(), nullable=False
    )

    user: Mapped[User] = relationship("User", back_populates="enterprise_inquiries")


class PriceOverride(Base):
    """A price set by an admin on Admin → Plans & pricing, in place of the built-in
    default in services/credits.py. No row = the default price applies."""

    __tablename__ = "price_overrides"
    __table_args__ = (CheckConstraint("price_usd > 0", name="ck_price_overrides_positive"),)

    # "plan:<plan id>" (monthly price) or "pack:<pack id>"
    item_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    price_usd: Mapped[float] = mapped_column(Float, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now(), nullable=False
    )
    updated_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class AppSetting(Base):
    """A value an admin sets in the app, in place of the server default from config
    (e.g. "free_monthly_credits"). No row = the default applies."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[str] = mapped_column(String(200), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now(), nullable=False
    )
    updated_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class NewsletterSubscriber(Base):
    """An address signed up from the newsletter box in the landing-page footer."""

    __tablename__ = "newsletter_subscribers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now(), nullable=False
    )
    # Set when they unsubscribe. The row stays, so the address is never mailed again
    # unless they subscribe again themselves.
    unsubscribed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LoginThrottle(Base):
    """Failed sign-in attempts per email, per IP address and per two-step challenge.

    Keyed by a SHA-256 of e.g. "email:ann@example.com", so the table never stores the
    address itself and an email with no account is throttled exactly like a real one.
    """

    __tablename__ = "login_throttles"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
