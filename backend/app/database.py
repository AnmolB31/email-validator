"""Database engine, session factory, and lifecycle helpers."""

from __future__ import annotations

import logging
from collections.abc import Generator
from datetime import datetime, timezone

from sqlalchemy import create_engine, event, func, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import RESULTS_DIR, UPLOAD_DIR, get_settings

logger = logging.getLogger("vali-mail")


class Base(DeclarativeBase):
    pass


def utc_day(db: Session, column):
    """A timestamp column's UTC calendar day as "YYYY-MM-DD", so daily charts are counted by the
    database (GROUP BY) instead of loading every row into Python."""
    if db.get_bind().dialect.name == "postgresql":
        return func.to_char(func.timezone("UTC", column), "YYYY-MM-DD")
    return func.date(column)  # SQLite stores the UTC wall-clock time as text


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
    "ix_verifications_created_at",  # ix_verifications_created_status
    "ix_verifications_email_blind_index",  # ix_verifications_user_blind_index
)

# (name, table, columns) — composite indexes matching the app's queries
COMPOSITE_INDEXES = (
    ("ix_verifications_user_created", "verifications", "user_id, created_at"),
    ("ix_verifications_created_status", "verifications", "created_at, status"),
    (
        "ix_verifications_user_status_created",
        "verifications",
        "user_id, status, created_at",
    ),
    ("ix_verifications_user_blind_index", "verifications", "user_id, email_blind_index"),
    ("ix_users_created_at", "users", "created_at"),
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
        _ensure_column(conn, "credit_wallets", "plan_balance", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "credit_wallets", "plan_refundable", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "users", "plan_billing", "VARCHAR(8) NOT NULL DEFAULT 'monthly'")
        _ensure_column(conn, "users", "paid_since", "TIMESTAMP")
        _ensure_column(conn, "users", "plan_cancelled_at", "TIMESTAMP")
        _ensure_column(conn, "users", "username", "VARCHAR(30) DEFAULT ''")
        _ensure_column(conn, "users", "google_sub", "VARCHAR(255)")
        _ensure_column(conn, "users", "password_changed_at", "TIMESTAMP")
        _ensure_column(conn, "users", "last_login_at", "TIMESTAMP")
        _ensure_column(conn, "users", "updated_at", "TIMESTAMP")
        _ensure_column(conn, "users", "mfa_secret", "TEXT")
        _ensure_column(conn, "users", "mfa_enabled_at", "TIMESTAMP")
        _ensure_column(conn, "users", "mfa_last_step", "INTEGER")
        _ensure_column(conn, "users", "mfa_recovery_codes", "TEXT")
        _ensure_column(conn, "newsletter_subscribers", "unsubscribed_at", "TIMESTAMP")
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
        if "users" in inspect(conn).get_table_names():
            insp = inspect(conn)
            google_sub_unique = any(
                u["column_names"] == ["google_sub"] for u in insp.get_unique_constraints("users")
            ) or any(
                i.get("unique") and i["column_names"] == ["google_sub"]
                for i in insp.get_indexes("users")
            )
            if not google_sub_unique:
                conn.execute(
                    text(
                        "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_google_sub "
                        "ON users (google_sub)"
                    )
                )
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


def _sqlite_sync_users_checks() -> None:
    """Rebuild the SQLite users table when its CHECK constraints are older than the model.

    SQLite cannot ALTER a CHECK constraint (e.g. a new plan id), so the table is
    rebuilt the documented way: foreign keys off (so dropping the old table does
    not cascade-delete wallets, sessions, history …), copy rows, swap, verify.
    PostgreSQL gets the same change from an Alembic migration.
    """
    from sqlalchemy.schema import CreateIndex, CreateTable

    from app.models import User

    table = User.__table__
    raw = engine.raw_connection()
    try:
        dbapi = raw.driver_connection
        cur = dbapi.cursor()
        row = cur.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='users'"
        ).fetchone()
        wanted = next(
            str(c.sqltext) for c in table.constraints if getattr(c, "name", None) == "ck_users_plan"
        )
        if row is None or wanted in (row[0] or ""):
            return
        previous_isolation = dbapi.isolation_level
        dbapi.isolation_level = None  # manual transaction control
        cur.execute("PRAGMA foreign_keys=OFF")
        try:
            cur.execute("BEGIN IMMEDIATE")
            try:
                old_cols = [r[1] for r in cur.execute("PRAGMA table_info(users)").fetchall()]
                ddl = str(CreateTable(table).compile(dialect=engine.dialect))
                cur.execute(ddl.replace("CREATE TABLE users", "CREATE TABLE users__rebuild", 1))
                new_cols = [
                    r[1] for r in cur.execute("PRAGMA table_info(users__rebuild)").fetchall()
                ]
                cols = ", ".join(f'"{c}"' for c in new_cols if c in old_cols)
                before = cur.execute("SELECT count(*) FROM users").fetchone()[0]
                cur.execute(f"INSERT INTO users__rebuild ({cols}) SELECT {cols} FROM users")
                cur.execute("DROP TABLE users")
                cur.execute("ALTER TABLE users__rebuild RENAME TO users")
                for index in table.indexes:
                    cur.execute(str(CreateIndex(index).compile(dialect=engine.dialect)))
                after = cur.execute("SELECT count(*) FROM users").fetchone()[0]
                broken = cur.execute("PRAGMA foreign_key_check").fetchall()
                if after != before or broken:
                    raise RuntimeError(
                        f"users rebuild check failed (rows {before}->{after}, fk issues {len(broken)})"
                    )
                cur.execute("COMMIT")
                logger.info("Rebuilt users table with updated CHECK constraints (%s rows)", after)
            except Exception:
                cur.execute("ROLLBACK")
                raise
        finally:
            cur.execute("PRAGMA foreign_keys=ON")
            dbapi.isolation_level = previous_isolation
    finally:
        raw.close()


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
        if _is_sqlite(settings.database_url):
            _sqlite_sync_users_checks()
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
