"""Money metrics for Admin → Analytics.

Everything is in USD, the only billing currency; the page converts for display.
Rates (churn, conversion, cost per check) cover the last WINDOW_DAYS days.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import CreditLedger, CreditWallet, DeletedUser, User
from app.services.credits import PAID_PLAN_IDS, pack_catalog, plan_catalog

WINDOW_DAYS = 30
# Ledger rows that give back credits for work that was never done (not checks performed)
_NOT_PERFORMED = ("refund_failed", "refund_cancelled")


def _percent(part: int, whole: int) -> float | None:
    return round(part / whole * 100, 1) if whole else None


def revenue_metrics(db: Session, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=WINDOW_DAYS)
    catalog = plan_catalog()
    customers = db.query(User).filter(User.role == "user")
    paying = User.plan.in_(PAID_PLAN_IDS)

    # MRR: monthly price, or the annual price spread over 12 months
    mrr = 0.0
    paying_customers = 0
    rows = (
        customers.filter(paying)
        .with_entities(User.plan, User.plan_billing, func.count(User.id))
        .group_by(User.plan, User.plan_billing)
    )
    for plan_id, billing, count in rows:
        plan = catalog[plan_id]
        mrr += (plan["annual_price_usd"] / 12 if billing == "annual" else plan["price_usd"]) * count
        paying_customers += count

    # Churn: customers paying at the start of the window who cancelled or were deleted in it
    paying_before = or_(User.paid_since.is_(None), User.paid_since < since)
    cancelled = customers.filter(
        User.plan == "free", User.plan_cancelled_at >= since, paying_before
    ).count()
    deleted = (
        db.query(func.count(DeletedUser.id))
        .filter(
            DeletedUser.role == "user",
            DeletedUser.plan.in_(PAID_PLAN_IDS),
            DeletedUser.deleted_at >= since,
        )
        .scalar()
    )
    churned = cancelled + deleted
    paying_at_start = customers.filter(paying, paying_before).count() + churned

    # Free-to-paid: of the users on Free during the window, how many started a paid plan
    converted = customers.filter(User.paid_since >= since).count()
    on_free = customers.filter(or_(User.plan == "free", User.paid_since >= since)).count()

    # Credits customers paid for and have not used yet (subscribers and pack buyers)
    pack_buyers = select(CreditLedger.user_id).where(CreditLedger.service_key == "pack")
    unused_prepaid = (
        db.query(func.coalesce(func.sum(CreditWallet.balance), 0))
        .join(User, User.id == CreditWallet.user_id)
        .filter(
            User.role == "user",
            or_(paying, CreditWallet.plan_balance > 0, CreditWallet.user_id.in_(pack_buyers)),
        )
        .scalar()
    )

    # Checks performed = credits used (1 credit = 1 check), minus work never done.
    # Refunded unknown results still count: the check ran and cost money.
    used = (
        db.query(func.coalesce(func.sum(-CreditLedger.delta), 0))
        .filter(
            CreditLedger.created_at >= since,
            CreditLedger.delta < 0,
            CreditLedger.service_key != "plan_expiry",
        )
        .scalar()
    )
    returned = (
        db.query(func.coalesce(func.sum(CreditLedger.delta), 0))
        .filter(CreditLedger.created_at >= since, CreditLedger.service_key.in_(_NOT_PERFORMED))
        .scalar()
    )
    checks = max(0, int(used) - int(returned))
    monthly_cost = get_settings().monthly_infra_cost_usd
    window_cost = monthly_cost * WINDOW_DAYS / 30

    prices = [p["price_per_1000_usd"] for p in catalog.values() if p["price_per_1000_usd"]]
    prices += [p["price_per_1000_usd"] for p in pack_catalog().values()]

    return {
        "window_days": WINDOW_DAYS,
        "mrr_usd": round(mrr, 2),
        "arr_usd": round(mrr * 12, 2),
        "paying_customers": paying_customers,
        "arpc_usd": round(mrr / paying_customers, 2) if paying_customers else None,
        "churned_customers": churned,
        "churn_rate": _percent(churned, paying_at_start),
        "converted_customers": converted,
        "conversion_rate": _percent(converted, on_free),
        "unused_prepaid_credits": int(unused_prepaid),
        "checks": checks,
        "monthly_cost_usd": monthly_cost or None,
        "cost_per_1000_checks_usd": (
            round(window_cost / checks * 1000, 4) if monthly_cost and checks else None
        ),
        "lowest_price_per_1000_usd": min(prices),
    }
