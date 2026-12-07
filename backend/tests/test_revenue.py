"""Revenue metrics for Admin → Analytics, on a small known set of customers."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import app.database as database
from app.config import get_settings
from app.database import Base
from app.models import CreditLedger, CreditWallet, DeletedUser, User
from app.services.revenue import revenue_metrics
from tests.test_credits import _register, app  # noqa: F401  (shared test database setup)

NOW = datetime(2026, 12, 7, 12, tzinfo=timezone.utc)
PACK_CREDITS = 1_500


def _ago(days: float) -> datetime:
    return NOW - timedelta(days=days)


@pytest.fixture
def db():
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def _customer(
    db: Session, name: str, plan: str = "free", *, balance: int = 0, plan_balance: int = 0, **fields
) -> User:
    user = User(email=f"{name}@example.com", username=name, password_hash="x", plan=plan, **fields)
    db.add(user)
    db.flush()
    db.add(CreditWallet(user_id=user.id, balance=balance, plan_balance=plan_balance))
    return user


def _ledger(db: Session, user: User, delta: int, service_key: str, days_ago: float = 1) -> None:
    db.add(
        CreditLedger(
            user_id=user.id,
            delta=delta,
            balance_after=0,
            reason=service_key,
            service_key=service_key,
            created_at=_ago(days_ago),
        )
    )


@pytest.fixture
def customers(db: Session) -> Session:
    a = _customer(db, "starter", "starter", balance=1_000, paid_since=_ago(100))  # paying all window
    _customer(db, "growth", "growth", plan_billing="annual", paid_since=_ago(10))  # converted in window
    _customer(db, "scale", "scale", balance=0)  # paying since before tracking began
    _customer(  # cancelled in the window, 300 subscription credits in their grace period
        db, "churned", balance=500, plan_balance=300, paid_since=_ago(200), plan_cancelled_at=_ago(5)
    )
    old = _customer(db, "oldchurn", balance=1_500, paid_since=_ago(300), plan_cancelled_at=_ago(40))
    _customer(db, "free", balance=250)  # never paid
    _customer(db, "admin", role="admin", balance=10_000)  # not a customer
    db.add(DeletedUser(former_user_id=900, email="gone@example.com", plan="business", deleted_at=_ago(3)))
    db.add(DeletedUser(former_user_id=901, email="long-gone@example.com", plan="business", deleted_at=_ago(60)))

    _ledger(db, old, PACK_CREDITS, "pack", days_ago=50)  # pack buyer: their credits are prepaid
    _ledger(db, a, -100, "verify")
    _ledger(db, a, -50, "bulk")
    _ledger(db, a, 10, "refund_unknown")  # the check still ran: counts
    _ledger(db, a, 5, "refund_failed")  # never ran: does not count
    _ledger(db, old, -300, "plan_expiry")  # not a check
    _ledger(db, a, -999, "verify", days_ago=40)  # outside the window
    db.commit()
    return db


def test_revenue_metrics(customers: Session, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(get_settings(), "monthly_infra_cost_usd", 29.0)
    m = revenue_metrics(customers, NOW)

    mrr = 23.99 + 849.90 / 12 + 899
    assert m["mrr_usd"] == pytest.approx(mrr, abs=0.01)
    assert m["arr_usd"] == pytest.approx(mrr * 12, abs=0.01)
    assert m["paying_customers"] == 3
    assert m["arpc_usd"] == pytest.approx(mrr / 3, abs=0.01)

    # Paying at the start: starter, scale, churned, deleted business → 2 of 4 left
    assert m["churned_customers"] == 2
    assert m["churn_rate"] == 50.0

    # On Free during the window: churned, oldchurn, free, growth → growth converted
    assert m["converted_customers"] == 1
    assert m["conversion_rate"] == 25.0

    # starter (paying) + churned (subscription credits left) + oldchurn (pack buyer)
    assert m["unused_prepaid_credits"] == 1_000 + 500 + 1_500

    assert m["checks"] == 100 + 50 - 5
    assert m["monthly_cost_usd"] == 29.0
    assert m["cost_per_1000_checks_usd"] == pytest.approx(29 / 145 * 1000)
    assert m["lowest_price_per_1000_usd"] == 0.4


def test_empty_metrics_have_no_rates(db: Session):
    m = revenue_metrics(db, NOW)
    assert m["mrr_usd"] == 0 and m["paying_customers"] == 0
    assert m["arpc_usd"] is None
    assert m["churn_rate"] is None and m["conversion_rate"] is None
    assert m["monthly_cost_usd"] is None and m["cost_per_1000_checks_usd"] is None


def test_plan_history_is_recorded_on_assign():
    with TestClient(app) as client:
        admin = client.post(
            "/api/v1/auth/login", json={"email": "admin@example.com", "password": "Admin@12345"}
        ).json()["access_token"]
        h = {"Authorization": f"Bearer {admin}"}
        user = _register(client, "revenue-history@example.com")
        uid = client.get("/api/v1/auth/me", headers=user).json()["id"]

        def assign(plan_id: str, billing: str = "monthly") -> User:
            res = client.post(
                "/api/v1/admin/credits/assign-plan",
                headers=h,
                json={"user_id": uid, "plan_id": plan_id, "billing": billing},
            )
            assert res.status_code == 200, res.text
            with database.SessionLocal() as s:
                return s.get(User, uid)

        u = assign("starter", "annual")
        assert (u.plan_billing, u.plan_cancelled_at) == ("annual", None)
        started = u.paid_since
        assert started is not None

        u = assign("growth")  # a change between paid plans keeps the subscription start
        assert (u.plan_billing, u.paid_since) == ("monthly", started)

        u = assign("free")  # cancellation
        assert u.plan_cancelled_at is not None and u.paid_since == started

        u = assign("starter")  # a new subscription
        assert u.plan_cancelled_at is None and u.paid_since > started

        res = client.get("/api/v1/admin/analytics", headers=h)
        assert res.status_code == 200, res.text
        revenue = res.json()["revenue"]
        assert revenue["window_days"] == 30
        assert revenue["paying_customers"] >= 1 and revenue["mrr_usd"] >= 23.99
