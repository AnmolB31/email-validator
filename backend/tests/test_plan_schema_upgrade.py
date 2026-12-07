"""Upgrading an existing SQLite database to accept the new "scale" plan id."""

import os
import sqlite3
from pathlib import Path

TEST_DB = Path(__file__).resolve().parents[1] / "test_plan_schema_upgrade.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["AUTO_CREATE_SCHEMA"] = "true"
os.environ["JWT_SECRET"] = "test-secret"
os.environ["DATA_ENCRYPTION_KEY"] = "test-data-key"

from app.config import get_settings  # noqa: E402

get_settings.cache_clear()

import pytest  # noqa: E402
from sqlalchemy.schema import CreateTable  # noqa: E402

import app.database as database  # noqa: E402
from app import models  # noqa: E402, F401
from app.database import Base, create_db_engine  # noqa: E402

CHILD_TABLES = ("credit_wallets", "credit_ledger", "auth_sessions", "account_events")


@pytest.fixture(autouse=True)
def own_engine():
    """Point the app at this test's database, and restore the shared engine afterwards."""
    saved_engine = database.engine
    yield
    database.engine.dispose()
    database.engine = saved_engine
    database.SessionLocal.configure(bind=saved_engine)


def _old_schema_db() -> None:
    """A database as created before the Scale plan existed, with related rows."""
    for suffix in ("", "-wal", "-shm"):
        Path(f"{TEST_DB}{suffix}").unlink(missing_ok=True)
    if database.engine is not None and str(database.engine.url).endswith(TEST_DB.name):
        database.engine.dispose()
    database.engine = create_db_engine(f"sqlite:///{TEST_DB.as_posix()}")
    database.SessionLocal.configure(bind=database.engine)
    Base.metadata.create_all(bind=database.engine)
    ddl = str(CreateTable(models.User.__table__).compile(dialect=database.engine.dialect))
    old_ddl = ddl.replace(", 'scale'", "")
    assert old_ddl != ddl
    con = sqlite3.connect(TEST_DB)
    con.execute("PRAGMA foreign_keys=OFF")
    con.execute("DROP TABLE users")
    con.execute(old_ddl)
    con.execute(
        "INSERT INTO users (id, email, username, full_name, password_hash, role, plan, is_active, created_at)"
        " VALUES (7, 'old@example.com', 'olduser', 'Old User', 'hash', 'user', 'business', 1, '2026-01-01')"
    )
    con.execute("INSERT INTO credit_wallets (user_id, balance, updated_at) VALUES (7, 123, '2026-01-01')")
    con.execute(
        "INSERT INTO credit_ledger (user_id, delta, balance_after, reason, created_at)"
        " VALUES (7, 123, 123, 'grant', '2026-01-01')"
    )
    con.execute(
        "INSERT INTO auth_sessions (id, user_id, jti, created_at, expires_at)"
        " VALUES ('s1', 7, 'j1', '2026-01-01', '2099-01-01')"
    )
    con.execute(
        "INSERT INTO account_events (user_id, event_type, created_at) VALUES (7, 'signup', '2026-01-01')"
    )
    con.commit()
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("UPDATE users SET plan = 'scale' WHERE id = 7")
    con.close()


def _counts() -> dict[str, int]:
    con = sqlite3.connect(TEST_DB)
    try:
        return {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("users", *CHILD_TABLES)}
    finally:
        con.close()


def test_rebuild_accepts_scale_and_keeps_related_rows():
    _old_schema_db()
    before = _counts()
    database._sqlite_sync_users_checks()
    assert _counts() == before  # nothing cascade-deleted
    con = sqlite3.connect(TEST_DB)
    try:
        con.execute("PRAGMA foreign_keys=ON")
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
        row = con.execute("SELECT email, plan FROM users WHERE id = 7").fetchone()
        assert row == ("old@example.com", "business")  # existing plan kept
        con.execute("UPDATE users SET plan = 'scale' WHERE id = 7")
        with pytest.raises(sqlite3.IntegrityError):
            con.execute("UPDATE users SET plan = 'platinum' WHERE id = 7")
        indexes = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE tbl_name='users' AND type='index'")}
        assert {"ix_users_role", "ix_users_plan"} <= indexes
    finally:
        con.close()


def test_rebuild_is_a_no_op_when_already_current():
    _old_schema_db()
    database._sqlite_sync_users_checks()
    con = sqlite3.connect(TEST_DB)
    sql_before = con.execute("SELECT sql FROM sqlite_master WHERE name='users'").fetchone()[0]
    con.close()
    database._sqlite_sync_users_checks()
    con = sqlite3.connect(TEST_DB)
    assert con.execute("SELECT sql FROM sqlite_master WHERE name='users'").fetchone()[0] == sql_before
    con.close()


def test_foreign_keys_back_on_after_rebuild():
    _old_schema_db()
    database._sqlite_sync_users_checks()
    with database.engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
