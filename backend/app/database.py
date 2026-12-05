"""Database engine, session factory, and lifecycle helpers."""

from __future__ import annotations

import logging
from collections.abc import Generator
from datetime import datetime, timezone

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import RESULTS_DIR, UPLOAD_DIR, get_settings

logger = logging.getLogger("vali-mail")


class Base(DeclarativeBase):
    pass


def _is_sqlite(url: str) -> bool:
    return url.startswith("sqlite:")


def _is_postgres(url: str) -> bool:
    return url.startswith("postgresql:") or url.startswith("postgres:")


def create_db_engine(database_url: str | None = None) -> Engine:
    settings = get_settings()
    url = database_url or settings.database_url

    if _is_sqlite(url):
        sqlite_engine = create_engine(
            url,
            connect_args={"check_same_thread": False, "timeout": 30},
            pool_pre_ping=True,
        )

        # WAL lets the bulk worker write while API requests read; busy_timeout
        # avoids "database is locked" under concurrent writers.
        @event.listens_for(sqlite_engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - trivial
            if ":memory:" in url:
                return
            cur = dbapi_conn.cursor()
            try:
                cur.execute("PRAGMA journal_mode=WAL")
                cur.execute("PRAGMA synchronous=NORMAL")
                cur.execute("PRAGMA busy_timeout=30000")
                # SQLite ignores FOREIGN KEY / ON DELETE CASCADE unless asked
                cur.execute("PRAGMA foreign_keys=ON")
            finally:
                cur.close()

        return sqlite_engine

    return create_engine(
        url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout,
        pool_recycle=settings.db_pool_recycle,
        pool_pre_ping=True,
        future=True,
    )


settings = get_settings()
engine = create_db_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _ensure_column(conn, table: str, column: str, ddl_type: str) -> bool:
    """Add a missing column. Returns True only if it was added just now."""
    insp = inspect(conn)
    if table not in insp.get_table_names():
        return False
    existing = {c["name"] for c in insp.get_columns(table)}
    if column in existing:
        return False
    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl_type}"))
    logger.info("Added missing column %s.%s", table, column)
    return True


# Indexes made redundant by a unique constraint or a composite index that
# starts with the same column (each one costs a write on every insert).
REDUNDANT_INDEXES = (
    "ix_users_email",  # uq_users_email
    "ix_users_username",  # uq_users_username
    "ix_verifications_user_id",  # ix_verifications_user_created
    "ix_verifications_status",  # ix_verifications_status_created
    "ix_bulk_jobs_user_id",  # ix_bulk_jobs_user_created
    "ix_bulk_jobs_status",  # ix_bulk_jobs_status_created
    "ix_credit_ledger_user_id",  # ix_credit_ledger_user_created
    "ix_engagement_events_email_blind_index",  # ix_engagement_events_blind_occurred
    "ix_address_rules_user_id",  # uq_address_rules_user_value
    "ix_password_reset_tokens_user_id",  # ix_password_reset_tokens_user_created
    "ix_email_verification_tokens_user_id",  # ix_email_verification_tokens_user_created
    # From the first PostgreSQL migration: these columns hold encrypted text
    # (random per write) and are never searched — lookups use email_blind_index
    "ix_verifications_original_email",
    "ix_verifications_normalized_email",
)

# (name, table, columns) — composite indexes matching the app's queries
COMPOSITE_INDEXES = (
    ("ix_verifications_user_created", "verifications", "user_id, created_at"),
    ("ix_bulk_jobs_user_created", "bulk_jobs", "user_id, created_at"),
    ("ix_credit_ledger_created_at", "credit_ledger", "created_at"),
    ("ix_password_reset_tokens_user_created", "password_reset_tokens", "user_id, created_at"),
    (
        "ix_email_verification_tokens_user_created",
        "email_verification_tokens",
        "user_id, created_at",
    ),
)


def apply_index_layout(conn) -> None:
    """Create the composite indexes, then drop the ones they make redundant."""
    tables = set(inspect(conn).get_table_names())
    for name, table, columns in COMPOSITE_INDEXES:
        if table in tables:
            conn.execute(text(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({columns})"))
    for name in REDUNDANT_INDEXES:
        conn.execute(text(f"DROP INDEX IF EXISTS {name}"))


def ensure_schema_upgrades() -> None:
    """Add privacy/auth columns on existing DBs (create_all won't alter)."""
    with engine.begin() as conn:
        _ensure_column(conn, "verifications", "user_id", "INTEGER")
        _ensure_column(conn, "verifications", "email_blind_index", "VARCHAR(64)")
        _ensure_column(conn, "bulk_jobs", "user_id", "INTEGER")
        _ensure_column(conn, "bulk_jobs", "callback_url", "VARCHAR(500)")
        _ensure_column(conn, "users", "plan", "VARCHAR(32) DEFAULT 'free'")
        _ensure_column(conn, "users", "plan_period_start", "TIMESTAMP")
        _ensure_column(conn, "users", "service_grants", "TEXT")
        _ensure_column(conn, "users", "username", "VARCHAR(30) DEFAULT ''")
        _ensure_column(conn, "users", "google_sub", "VARCHAR(255)")
        _ensure_column(conn, "users", "password_changed_at", "TIMESTAMP")
        _ensure_column(conn, "users", "last_login_at", "TIMESTAMP")
        _ensure_column(conn, "users", "updated_at", "TIMESTAMP")
        _ensure_column(
            conn,
            "email_verification_tokens",
            "purpose",
            "VARCHAR(16) NOT NULL DEFAULT 'signup'",
        )
        _ensure_column(conn, "email_verification_tokens", "requested_ip", "VARCHAR(64)")
        if _ensure_column(conn, "users", "email_verified_at", "TIMESTAMP"):
            # Accounts that existed before verification was introduced keep
            # working; only new sign-ups have to verify.
            conn.execute(
                text(
                    "UPDATE users SET email_verified_at = created_at "
                    "WHERE email_verified_at IS NULL"
                )
            )
        try:
            conn.execute(
                text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_google_sub "
                    "ON users (google_sub)"
                )
            )
        except Exception:  # noqa: BLE001 - created by create_all / Alembic already
            pass
        apply_index_layout(conn)
        # Backfill null plans / usernames on existing rows
        try:
            conn.execute(text("UPDATE users SET plan = 'free' WHERE plan IS NULL OR plan = ''"))
        except Exception:  # noqa: BLE001
            pass
        try:
            # Derive unique usernames from email local-part when missing
            rows = conn.execute(
                text("SELECT id, email, username FROM users WHERE username IS NULL OR username = ''")
            ).fetchall()
            used: set[str] = set()
            existing = conn.execute(text("SELECT lower(username) FROM users WHERE username IS NOT NULL AND username != ''")).fetchall()
            for (u,) in existing:
                if u:
                    used.add(str(u).lower())
            for row in rows:
                user_id, email, _ = row
                base = (str(email).split("@")[0] or f"user{user_id}").lower()
                base = "".join(ch if ch.isalnum() or ch in "._-" else "" for ch in base)
                if not base or not base[0].isalpha():
                    base = f"user{user_id}"
                base = base[:24]
                candidate = base
                n = 1
                while candidate.lower() in used:
                    candidate = f"{base}{n}"[:30]
                    n += 1
                used.add(candidate.lower())
                conn.execute(
                    text("UPDATE users SET username = :u WHERE id = :id"),
                    {"u": candidate, "id": user_id},
                )
        except Exception:  # noqa: BLE001
            pass


def seed_default_admin() -> None:
    """Create bootstrap admin if no users exist."""
    from app.models import User
    from app.services.credits import ensure_wallet_for_new_user
    from app.services.security import hash_password

    settings = get_settings()
    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.email == settings.seed_admin_email).first()
        if existing:
            if existing.email_verified_at is None:
                existing.email_verified_at = datetime.now(timezone.utc)
                db.commit()
            ensure_wallet_for_new_user(db, existing, is_seed_admin=True)
            return
        admin = User(
            email=settings.seed_admin_email.lower().strip(),
            username="admin",
            full_name=settings.seed_admin_name,
            password_hash=hash_password(settings.seed_admin_password),
            role="admin",
            is_active=True,
            email_verified_at=datetime.now(timezone.utc),
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)
        ensure_wallet_for_new_user(db, admin, is_seed_admin=True)
        logger.info("Seeded default admin user: %s", settings.seed_admin_email)
    finally:
        db.close()


def init_db() -> None:
    from app import models  # noqa: F401

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    if settings.auto_create_schema:
        Base.metadata.create_all(bind=engine)
        ensure_schema_upgrades()
    # Production (Alembic-managed schema) needs an admin too
    try:
        seed_default_admin()
    except Exception:  # noqa: BLE001
        logger.exception(
            "Could not create the admin user — has `alembic upgrade head` been run?"
        )


def check_database() -> dict:
    dialect = engine.dialect.name
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"ok": True, "dialect": dialect}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "dialect": dialect, "error": type(exc).__name__}


def database_backend_label() -> str:
    if _is_postgres(settings.database_url):
        return "postgresql"
    if _is_sqlite(settings.database_url):
        return "sqlite"
    return engine.dialect.name
