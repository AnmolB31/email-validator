"""Per-user credit wallet, named plans, packs, and fair billing."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import CreditLedger, CreditWallet, User

logger = logging.getLogger("vali-mail.credits")

PLAN_IDS = ("free", "starter", "growth", "business")


def pricing_catalog() -> dict[str, int]:
    s = get_settings()
    return {
        "verify": s.credit_cost_verify,
        "bulk_row": s.credit_cost_bulk_row,
        "finder": s.credit_cost_finder,
        "activity": s.credit_cost_activity,
        "server_test": s.credit_cost_server_test,
        "dmarc": s.credit_cost_dmarc,
        "blacklist": s.credit_cost_blacklist,
        "scoring": s.credit_cost_verify,
    }


def pack_catalog() -> dict[str, dict]:
    s = get_settings()
    return {
        "topup_100": {
            "id": "topup_100",
            "name": "Starter Pack",
            "credits": s.credit_pack_100,
            "price_usd": 9,
            "per_credit_usd": round(9 / max(1, s.credit_pack_100), 4),
            "blurb": "Quick top-up for light cleaning",
        },
        "topup_500": {
            "id": "topup_500",
            "name": "Growth Pack",
            "credits": s.credit_pack_500,
            "price_usd": 29,
            "per_credit_usd": round(29 / max(1, s.credit_pack_500), 4),
            "blurb": "Best mid-cycle refill",
            "popular": True,
        },
        "topup_2000": {
            "id": "topup_2000",
            "name": "Business Pack",
            "credits": s.credit_pack_2000,
            "price_usd": 79,
            "per_credit_usd": round(79 / max(1, s.credit_pack_2000), 4),
            "blurb": "For bulk list runs",
        },
        "topup_10000": {
            "id": "topup_10000",
            "name": "Scale Pack",
            "credits": s.credit_pack_10000,
            "price_usd": 249,
            "per_credit_usd": round(249 / max(1, s.credit_pack_10000), 4),
            "blurb": "Agency / high-volume top-up",
        },
    }


def plan_catalog() -> dict[str, dict]:
    s = get_settings()
    return {
        "free": {
            "id": "free",
            "name": "Free",
            "monthly_credits": s.plan_free_credits,
            "price_usd": 0,
            "blurb": "Evaluate Vali-Mail with a limited monthly allotment",
            "popular": False,
            "features": [
                f"{s.plan_free_credits:,} credits / month",
                "Single email verification",
                "Basic services (as granted)",
                "Fair billing — unknown results free",
                "Community support",
            ],
        },
        "starter": {
            "id": "starter",
            "name": "Starter",
            "monthly_credits": s.plan_starter_credits,
            "price_usd": 49,
            "blurb": "For solo operators cleaning lists every week",
            "popular": False,
            "features": [
                f"{s.plan_starter_credits:,} credits / month",
                "Bulk CSV verification",
                "Email finder & scoring",
                "Activity likelihood",
                "Monthly auto-refill",
                "Email support",
            ],
        },
        "growth": {
            "id": "growth",
            "name": "Growth",
            "monthly_credits": s.plan_growth_credits,
            "price_usd": 149,
            "blurb": "For teams running regular list hygiene",
            "popular": True,
            "features": [
                f"{s.plan_growth_credits:,} credits / month",
                "Everything in Starter",
                "Full services suite access",
                "Priority fair-billing refunds",
                "Monthly auto-refill",
                "Priority support",
            ],
        },
        "business": {
            "id": "business",
            "name": "Business",
            "monthly_credits": s.plan_business_credits,
            "price_usd": 349,
            "blurb": "For agencies and high-volume API usage",
            "popular": False,
            "features": [
                f"{s.plan_business_credits:,} credits / month",
                "Everything in Growth",
                "Highest monthly allotment",
                "Dedicated onboarding (POC)",
                "Monthly auto-refill",
                "Priority + SLA-style support",
            ],
        },
    }


def cost_for(service_key: str) -> int:
    prices = pricing_catalog()
    if service_key not in prices:
        raise HTTPException(status_code=400, detail=f"Unknown service: {service_key}")
    return prices[service_key]


def get_or_create_wallet(db: Session, user_id: int, *, initial_balance: int = 0) -> CreditWallet:
    wallet = db.query(CreditWallet).filter(CreditWallet.user_id == user_id).first()
    if wallet:
        return wallet
    wallet = CreditWallet(
        user_id=user_id,
        balance=max(0, initial_balance),
        updated_at=datetime.now(timezone.utc),
    )
    db.add(wallet)
    db.flush()
    if initial_balance > 0:
        db.add(
            CreditLedger(
                user_id=user_id,
                delta=initial_balance,
                balance_after=initial_balance,
                reason="Welcome credits",
                service_key="grant",
                ref_id=None,
            )
        )
    return wallet


def get_balance(db: Session, user_id: int) -> int:
    wallet = get_or_create_wallet(db, user_id)
    db.commit()
    return wallet.balance


def ensure_credits(db: Session, user: User, cost: int) -> CreditWallet:
    if cost < 0:
        raise HTTPException(status_code=400, detail="Invalid credit cost")
    maybe_refill_plan(db, user)
    wallet = get_or_create_wallet(db, user.id)
    if wallet.balance < cost:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                f"Out of credits. Required {cost}, balance {wallet.balance}. "
                "Ask an admin to top up your wallet or assign a plan."
            ),
        )
    return wallet


def debit(
    db: Session,
    user: User,
    cost: int,
    *,
    service_key: str,
    reason: str,
    ref_id: str | None = None,
) -> int:
    """Atomically ensure + debit. Raises 402 if insufficient. Returns balance after."""
    maybe_refill_plan(db, user)
    if cost == 0:
        return get_or_create_wallet(db, user.id).balance
    if cost < 0:
        raise HTTPException(status_code=400, detail="Invalid debit amount")

    wallet = (
        db.query(CreditWallet)
        .filter(CreditWallet.user_id == user.id)
        .with_for_update()
        .first()
    )
    if wallet is None:
        wallet = get_or_create_wallet(db, user.id)
        db.flush()
        wallet = (
            db.query(CreditWallet)
            .filter(CreditWallet.user_id == user.id)
            .with_for_update()
            .first()
        )
    assert wallet is not None

    if wallet.balance < cost:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                f"Out of credits. Required {cost}, balance {wallet.balance}. "
                "Ask an admin to top up your wallet or assign a plan."
            ),
        )

    wallet.balance -= cost
    wallet.updated_at = datetime.now(timezone.utc)
    db.add(
        CreditLedger(
            user_id=user.id,
            delta=-cost,
            balance_after=wallet.balance,
            reason=reason,
            service_key=service_key,
            ref_id=ref_id,
        )
    )
    db.commit()
    db.refresh(wallet)
    return wallet.balance


def credit(
    db: Session,
    user: User,
    amount: int,
    *,
    reason: str,
    service_key: str = "grant",
    ref_id: str | None = None,
) -> int:
    if amount <= 0:
        raise HTTPException(status_code=400, detail="Grant amount must be positive")

    wallet = (
        db.query(CreditWallet)
        .filter(CreditWallet.user_id == user.id)
        .with_for_update()
        .first()
    )
    if wallet is None:
        wallet = get_or_create_wallet(db, user.id, initial_balance=0)
        db.flush()
        wallet = (
            db.query(CreditWallet)
            .filter(CreditWallet.user_id == user.id)
            .with_for_update()
            .first()
        )
    assert wallet is not None

    wallet.balance += amount
    wallet.updated_at = datetime.now(timezone.utc)
    db.add(
        CreditLedger(
            user_id=user.id,
            delta=amount,
            balance_after=wallet.balance,
            reason=reason,
            service_key=service_key,
            ref_id=ref_id,
        )
    )
    db.commit()
    db.refresh(wallet)
    return wallet.balance


def grant_pack(db: Session, user: User, pack_id: str) -> int:
    packs = pack_catalog()
    pack = packs.get(pack_id)
    if not pack:
        raise HTTPException(status_code=400, detail="Unknown pack id")
    amount = int(pack["credits"])
    return credit(
        db,
        user,
        amount,
        reason=f"Pack grant: {pack['name']}",
        service_key="pack",
        ref_id=pack_id,
    )


def refund_unknown(
    db: Session,
    user: User,
    amount: int,
    *,
    reason: str,
    ref_id: str | None = None,
) -> int | None:
    """Refund credits for inconclusive (unknown) results. No-op if disabled or amount<=0."""
    settings = get_settings()
    if not settings.credit_refund_unknown or amount <= 0:
        return None
    return credit(
        db,
        user,
        amount,
        reason=reason,
        service_key="refund_unknown",
        ref_id=ref_id,
    )


@contextmanager
def charged(
    db: Session,
    user: User,
    amount: int,
    *,
    service_key: str,
    reason: str,
    ref_id: str | None = None,
) -> Iterator[int]:
    """Debit ``amount`` up front; refund it in full if the block raises.

    Customers are never billed for a request that failed — whether the failure
    is bad input (HTTPException 4xx) or an unexpected server/network error.
    """
    debit(db, user, amount, service_key=service_key, reason=reason, ref_id=ref_id)
    try:
        yield amount
    except BaseException:
        if amount > 0:
            try:
                db.rollback()
                credit(
                    db,
                    user,
                    amount,
                    reason=f"Refund: {reason} failed",
                    service_key="refund_failed",
                    ref_id=ref_id,
                )
            except Exception:  # noqa: BLE001 - never mask the original error
                logger.exception("Could not refund %s credit(s) to user %s", amount, user.id)
        raise


def _period_elapsed(user: User, *, now: datetime | None = None) -> bool:
    settings = get_settings()
    now = now or datetime.now(timezone.utc)
    start = user.plan_period_start
    if start is None:
        return True
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    return now >= start + timedelta(days=settings.plan_period_days)


def maybe_refill_plan(db: Session, user: User) -> int | None:
    """If the plan period rolled over, grant another monthly allotment (paid plans only).

    Free stays on welcome / one-time allotment after assign — no auto monthly refill
    (keeps demo abuse low). Starter+ refill every PLAN_PERIOD_DAYS.
    """
    plan_id = (user.plan or "free").lower()
    if plan_id == "free":
        return None
    if plan_id not in plan_catalog():
        return None
    if not _period_elapsed(user):
        return None

    catalog = plan_catalog()[plan_id]
    amount = int(catalog["monthly_credits"])
    now = datetime.now(timezone.utc)
    user.plan_period_start = now
    db.add(user)
    db.flush()
    return credit(
        db,
        user,
        amount,
        reason=f"Monthly refill: {catalog['name']}",
        service_key="plan_refill",
        ref_id=plan_id,
    )


def assign_plan(
    db: Session,
    user: User,
    plan_id: str,
    *,
    grant_credits: bool = True,
    by_email: str | None = None,
) -> tuple[str, int]:
    """Set user plan and optionally grant the plan's monthly credits. Returns (plan, balance)."""
    plan_id = plan_id.lower().strip()
    catalog = plan_catalog()
    if plan_id not in catalog:
        raise HTTPException(status_code=400, detail="Unknown plan id")

    plan = catalog[plan_id]
    now = datetime.now(timezone.utc)
    user.plan = plan_id
    user.plan_period_start = now
    db.add(user)
    db.flush()

    balance = get_or_create_wallet(db, user.id).balance
    db.commit()

    if grant_credits:
        amount = int(plan["monthly_credits"])
        who = f" by {by_email}" if by_email else ""
        balance = credit(
            db,
            user,
            amount,
            reason=f"Plan assign: {plan['name']}{who}",
            service_key="plan_assign",
            ref_id=plan_id,
        )
    else:
        db.refresh(user)
        balance = get_or_create_wallet(db, user.id).balance
        db.commit()

    return plan_id, balance


def ensure_wallet_for_new_user(db: Session, user: User, *, is_seed_admin: bool = False) -> None:
    settings = get_settings()
    amount = settings.seed_admin_credits if is_seed_admin else settings.welcome_credits
    if not user.plan:
        user.plan = "free"
    if user.plan_period_start is None:
        user.plan_period_start = datetime.now(timezone.utc)
        db.add(user)
    existing = db.query(CreditWallet).filter(CreditWallet.user_id == user.id).first()
    if existing:
        db.commit()
        return
    get_or_create_wallet(db, user.id, initial_balance=amount)
    db.commit()
