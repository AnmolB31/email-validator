"""Per-user credit wallet, named plans, packs, and fair billing."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import database
from app.config import get_settings
from app.models import AppSetting, CreditLedger, CreditWallet, PriceOverride, User

logger = logging.getLogger("vali-mail.credits")

# Plan ids are stored on users.plan; never rename an existing id, only change its values.
PLAN_IDS = ("free", "starter", "growth", "business", "scale")
PAID_PLAN_IDS = tuple(p for p in PLAN_IDS if p != "free")

# Default monthly list prices in USD; an admin can change them (price_overrides).
# The annual price is always 10 × the monthly price.
PLAN_MONTHLY_PRICE_USD = {
    "free": 0.0,
    "starter": 23.99,
    "growth": 84.99,
    "business": 249.0,
    "scale": 899.0,
}
ANNUAL_MONTHS_CHARGED = 10

# Rows of the "Compare plans" table (key, label), in display order
PLAN_COMPARISON_ROWS = (
    ("checks", "Syntax, domain/MX, mailbox (SMTP), disposable and role-based checks"),
    ("api", "REST API & API keys"),
    ("bulk", "Bulk CSV verification"),
    ("finder", "Email finder & scoring"),
    ("activity", "Activity likelihood"),
    ("full_suite", "Full services suite"),
    ("auto_refill", "Monthly auto-refill"),
    ("onboarding", "Dedicated onboarding"),
)
# Unknown results and duplicates are free on every plan: one rule, shown under the plans.
# Email finder and activity data have real data costs, so they start at Growth;
# dedicated onboarding is Enterprise only.
_BASE = ("checks", "api")
_STARTER = _BASE + ("bulk", "auto_refill")
_GROWTH = _STARTER + ("finder", "activity", "full_suite")
PLAN_INCLUDES = {
    "free": _BASE,
    "starter": _STARTER,
    "growth": _GROWTH,
    "business": _GROWTH,
    "scale": _GROWTH,
}
PLAN_SUPPORT = {
    "free": "Community",
    "starter": "Email",
    "growth": "Priority",
    "business": "Priority + SLA",
    "scale": "Priority + SLA",
}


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


# PAYG top-up packs: (credits, default USD price). Pack credits never expire.
PACKS = (
    (1_500, 2.99),
    (10_000, 12.99),
    (75_000, 59.99),
    (150_000, 99.99),
    (500_000, 299.99),
    (1_000_000, 449.99),
)
BEST_VALUE_PACK_CREDITS = 1_000_000

# ---- Prices and settings set by an admin ------------------------------------
# Kept for a few seconds per API process, so every worker shows a new value
# within PRICE_CACHE_SECONDS without a database read on every request.
PRICE_CACHE_SECONDS = 30
MAX_PRICE_USD = 1_000_000
_price_cache: tuple[float, dict[str, float], dict[str, str]] | None = None
_price_cache_lock = threading.Lock()


def _admin_values() -> tuple[dict[str, float], dict[str, str]]:
    """(admin prices by item id, admin settings by key), cached."""
    global _price_cache
    with _price_cache_lock:
        if _price_cache and time.monotonic() - _price_cache[0] < PRICE_CACHE_SECONDS:
            return _price_cache[1], _price_cache[2]
        try:
            with database.SessionLocal() as db:
                prices = {row.item_id: float(row.price_usd) for row in db.query(PriceOverride)}
                settings = {row.key: row.value for row in db.query(AppSetting)}
        except SQLAlchemyError:
            logger.warning("Could not read admin prices/settings; using the defaults", exc_info=True)
            prices, settings = {}, {}
        _price_cache = (time.monotonic(), prices, settings)
        return prices, settings


def price_overrides() -> dict[str, float]:
    """Admin-set prices by item id ("plan:starter", "pack:topup_1500")."""
    return _admin_values()[0]


# ---- Free plan credits ---------------------------------------------------------
# Every account gets this many credits when it signs up, and Free accounts are
# topped back up to it on the 1st of each month. An admin sets it on
# Admin → Plans & pricing; until then PLAN_FREE_CREDITS / WELCOME_CREDITS apply.
FREE_CREDITS_KEY = "free_monthly_credits"
MAX_FREE_CREDITS = 1_000_000


def _free_credits_override() -> int | None:
    raw = _admin_values()[1].get(FREE_CREDITS_KEY)
    try:
        return int(raw) if raw is not None else None
    except ValueError:
        return None


def free_credits_customized() -> bool:
    return _free_credits_override() is not None


def free_monthly_credits() -> int:
    """The Free plan's monthly allotment."""
    override = _free_credits_override()
    return override if override is not None else get_settings().plan_free_credits


def signup_credits() -> int:
    """Credits a new account starts with: the Free plan's first month."""
    override = _free_credits_override()
    return override if override is not None else get_settings().welcome_credits


def set_free_monthly_credits(db: Session, admin: User, credits: int | None) -> None:
    """Save the Free plan's monthly credits (also the sign-up grant). None goes back to the defaults."""
    if credits is not None and not 0 <= credits <= MAX_FREE_CREDITS:
        raise HTTPException(status_code=400, detail=f"Free credits must be between 0 and {MAX_FREE_CREDITS:,}")
    row = db.get(AppSetting, FREE_CREDITS_KEY)
    if credits is None:
        if row is not None:
            db.delete(row)
    elif row is None:
        db.add(AppSetting(key=FREE_CREDITS_KEY, value=str(credits), updated_by=admin.id))
    else:
        row.value, row.updated_at, row.updated_by = str(credits), datetime.now(timezone.utc), admin.id
    db.commit()
    clear_price_cache()
    logger.info("Admin %s set the Free plan's monthly credits to %s", admin.id, credits)


def clear_price_cache() -> None:
    global _price_cache
    with _price_cache_lock:
        _price_cache = None


def default_prices() -> dict[str, float]:
    """Built-in price of every item an admin can price: paid plans (monthly) and packs."""
    prices = {f"plan:{plan_id}": PLAN_MONTHLY_PRICE_USD[plan_id] for plan_id in PAID_PLAN_IDS}
    prices.update({f"pack:topup_{credits}": price for credits, price in PACKS})
    return prices


def admin_price_list() -> list[dict]:
    """Every editable price with its default, for Admin → Plans & pricing."""
    defaults = default_prices()
    plans = plan_catalog()
    items = [
        {
            "id": f"plan:{plan_id}",
            "kind": "plan",
            "name": plans[plan_id]["name"],
            "credits": plans[plan_id]["monthly_credits"],
            "price_usd": plans[plan_id]["price_usd"],
            "default_price_usd": defaults[f"plan:{plan_id}"],
        }
        for plan_id in PAID_PLAN_IDS
    ]
    items += [
        {
            "id": f"pack:{pack['id']}",
            "kind": "pack",
            "name": pack["name"],
            "credits": pack["credits"],
            "price_usd": pack["price_usd"],
            "default_price_usd": defaults[f"pack:{pack['id']}"],
        }
        for pack in pack_catalog().values()
    ]
    return items


def set_prices(db: Session, admin: User, prices: dict[str, float | None]) -> None:
    """Save admin prices. None, or the default price itself, goes back to the default."""
    defaults = default_prices()
    unknown = sorted(set(prices) - set(defaults))
    if unknown:
        raise HTTPException(status_code=400, detail=f"Unknown price item: {', '.join(unknown)}")
    now = datetime.now(timezone.utc)
    for item_id, price in prices.items():
        row = db.get(PriceOverride, item_id)
        price = None if price is None else round(float(price), 2)
        if price is not None and not 0 < price <= MAX_PRICE_USD:
            raise HTTPException(
                status_code=400, detail=f"Price must be between $0.01 and ${MAX_PRICE_USD:,}"
            )
        if price is None or price == defaults[item_id]:
            if row is not None:
                db.delete(row)
        elif row is None:
            db.add(PriceOverride(item_id=item_id, price_usd=price, updated_at=now, updated_by=admin.id))
        else:
            row.price_usd, row.updated_at, row.updated_by = price, now, admin.id
    db.commit()
    clear_price_cache()
    logger.info("Admin %s changed prices: %s", admin.id, prices)


def pack_catalog() -> dict[str, dict]:
    overrides = price_overrides()
    catalog: dict[str, dict] = {}
    for credits, default_price in PACKS:
        pack_id = f"topup_{credits}"
        price = overrides.get(f"pack:{pack_id}", default_price)
        label = f"{credits // 1_000_000}M" if credits >= 1_000_000 else f"{credits / 1000:g}K"
        catalog[pack_id] = {
            "id": pack_id,
            "name": f"{label} Pack",
            "credits": credits,
            "price_usd": price,
            "price_per_1000_usd": round(price / credits * 1000, 2),
            "popular": credits == BEST_VALUE_PACK_CREDITS,
        }
    return catalog


def _plan_prices(plan_id: str, monthly_credits: int) -> dict:
    monthly = price_overrides().get(f"plan:{plan_id}", PLAN_MONTHLY_PRICE_USD[plan_id])
    return {
        "includes": list(PLAN_INCLUDES[plan_id]),
        "support": PLAN_SUPPORT[plan_id],
        "price_usd": monthly,
        "annual_price_usd": round(monthly * ANNUAL_MONTHS_CHARGED, 2),
        # Cost per 1,000 checks (1 credit = 1 check); None for the free plan
        "price_per_1000_usd": (
            round(monthly / monthly_credits * 1000, 2) if monthly and monthly_credits else None
        ),
    }


def plan_catalog() -> dict[str, dict]:
    s = get_settings()
    free_credits = free_monthly_credits()
    return {
        "free": {
            "id": "free",
            "name": "Free",
            "monthly_credits": free_credits,
            **_plan_prices("free", free_credits),
            "blurb": "Evaluate Vali-Mail with a limited monthly allotment",
            "popular": False,
            "features": [
                f"{free_credits:,} credits / month",
                "Resets on the 1st of each month (no rollover)",
                f"Bulk files up to {s.free_bulk_max_rows:,} rows",
                "Single email verification",
                "Syntax, domain/MX, mailbox (SMTP), disposable and role-based checks",
                "Community support",
            ],
        },
        "starter": {
            "id": "starter",
            "name": "Starter",
            "monthly_credits": s.plan_starter_credits,
            **_plan_prices("starter", s.plan_starter_credits),
            "blurb": "For solo operators cleaning lists every week",
            "popular": False,
            "features": [
                f"{s.plan_starter_credits:,} credits / month",
                "Bulk CSV verification",
                "Monthly auto-refill",
                "Email support",
            ],
        },
        "growth": {
            "id": "growth",
            "name": "Growth",
            "monthly_credits": s.plan_growth_credits,
            **_plan_prices("growth", s.plan_growth_credits),
            "blurb": "For teams running regular list hygiene",
            "popular": True,
            "features": [
                f"{s.plan_growth_credits:,} credits / month",
                "Everything in Starter",
                "Email finder & scoring",
                "Activity likelihood",
                "Full services suite access",
                "Monthly auto-refill",
                "Priority support",
            ],
        },
        "business": {
            "id": "business",
            "name": "Business",
            "monthly_credits": s.plan_business_credits,
            **_plan_prices("business", s.plan_business_credits),
            "blurb": "For agencies and high-volume API usage",
            "popular": False,
            "features": [
                f"{s.plan_business_credits:,} credits / month",
                "Everything in Growth",
                "Monthly auto-refill",
                "Priority + SLA-style support",
            ],
        },
        "scale": {
            "id": "scale",
            "name": "Scale",
            "monthly_credits": s.plan_scale_credits,
            **_plan_prices("scale", s.plan_scale_credits),
            "blurb": "For platforms verifying millions of addresses a month",
            "popular": False,
            "features": [
                f"{s.plan_scale_credits:,} credits / month",
                "Everything in Business",
                "Highest monthly allotment",
                "Lowest cost per check",
                "Monthly auto-refill",
                "Priority + SLA-style support",
            ],
        },
    }


def enterprise_offer() -> dict:
    """The "Enterprise: Contact us" card — not an assignable plan."""
    s = get_settings()
    return {
        "name": "Enterprise",
        "min_monthly_credits": s.plan_scale_credits,
        "contact_email": s.sales_contact_email.strip() or None,
        "includes": [key for key, _ in PLAN_COMPARISON_ROWS],
        "support": "Dedicated",
        "blurb": f"More than {s.plan_scale_credits:,} checks a month",
        "features": [
            f"Above {s.plan_scale_credits:,} credits / month",
            "Custom volume pricing",
            "Annual or monthly billing",
            "Dedicated onboarding",
            "Dedicated support",
        ],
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


def bulk_row_limit(db: Session, user: User) -> int:
    """Most email rows one bulk file may hold for this account.

    The Free plan's smaller limit applies while the account only has its monthly free credits.
    Credits above that allotment (an admin grant or a pack, see _reset_free_credits) may be
    spent on files up to the full limit; the upfront charge still needs enough credits.
    """
    s = get_settings()
    if (user.plan or "free").lower() != "free":
        return s.bulk_max_rows
    if get_or_create_wallet(db, user.id).balance > free_monthly_credits():
        return s.bulk_max_rows
    return min(s.free_bulk_max_rows, s.bulk_max_rows)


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
    # Subscription credits are used first (they are the only ones that can expire)
    from_plan = min(cost, wallet.plan_balance)
    wallet.plan_balance -= from_plan
    wallet.plan_refundable += from_plan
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
    plan_credits: bool = False,
) -> int:
    """Add credits. ``plan_credits`` marks a paid plan's allotment (subscription credits)."""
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
    if plan_credits:
        wallet.plan_balance += amount
    elif service_key.startswith("refund"):
        # A refund returns subscription credits to the subscription part, never more than were spent
        back = min(amount, wallet.plan_refundable)
        wallet.plan_balance += back
        wallet.plan_refundable -= back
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


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def plan_credits_expire_at(user: User) -> datetime | None:
    """When unused subscription credits expire: only after a paid plan was cancelled."""
    if user.plan_cancelled_at is None:
        return None
    return _aware(user.plan_cancelled_at) + timedelta(days=get_settings().plan_cancel_grace_days)


def _expire_cancelled_plan_credits(db: Session, user: User) -> None:
    """Remove unused subscription credits once the grace period after a cancellation ends.

    Pack and granted credits are not touched: they never expire.
    """
    now = datetime.now(timezone.utc)
    expires = plan_credits_expire_at(user)
    if expires is None or now < expires:
        return
    wallet = (
        db.query(CreditWallet)
        .filter(CreditWallet.user_id == user.id)
        .with_for_update()
        .populate_existing()
        .first()
    )
    if wallet is None or (wallet.plan_balance == 0 and wallet.plan_refundable == 0):
        return  # nothing left (or another request just expired it)
    amount = min(wallet.plan_balance, wallet.balance)
    wallet.plan_balance = 0
    # Later refunds of old subscription spending go to the never-expiring part
    wallet.plan_refundable = 0
    if amount > 0:
        wallet.balance -= amount
        wallet.updated_at = now
        db.add(
            CreditLedger(
                user_id=user.id,
                delta=-amount,
                balance_after=wallet.balance,
                reason=(
                    f"Expired: {amount:,} unused subscription credit(s), "
                    f"{get_settings().plan_cancel_grace_days} days after the plan was cancelled"
                ),
                service_key="plan_expiry",
                ref_id=None,
            )
        )
    db.commit()


def _reset_free_credits(db: Session, user: User) -> int | None:
    """Free plan: back up to the monthly allotment on the 1st of each month (UTC).

    Unused free credits do not roll over: the balance is topped up to the allotment,
    not added to. Credits above it (packs, admin grants) are kept, since packs never expire.
    """
    now = datetime.now(timezone.utc)
    start = user.plan_period_start
    if start is not None and start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    if start is not None and start >= now.replace(day=1, hour=0, minute=0, second=0, microsecond=0):
        return None
    user.plan_period_start = now
    db.add(user)
    db.flush()
    top_up = free_monthly_credits() - get_or_create_wallet(db, user.id).balance
    if top_up <= 0:
        db.commit()
        return None
    return credit(
        db, user, top_up, reason="Monthly free credits", service_key="plan_refill", ref_id="free"
    )


def maybe_refill_plan(db: Session, user: User) -> int | None:
    """Grant the plan's monthly credits when a new period starts.

    Free resets to its allotment on the 1st of each month (see _reset_free_credits).
    Starter+ add a full allotment every PLAN_PERIOD_DAYS (also for annual billing:
    annual plans are paid upfront, but credits still arrive month by month); unused
    subscription credits roll over. After a cancellation they expire once the grace
    period ends (see _expire_cancelled_plan_credits).
    """
    _expire_cancelled_plan_credits(db, user)
    plan_id = (user.plan or "free").lower()
    if plan_id == "free":
        return _reset_free_credits(db, user)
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
        plan_credits=True,
    )


def assign_plan(
    db: Session,
    user: User,
    plan_id: str,
    *,
    grant_credits: bool = True,
    by_email: str | None = None,
    billing: str = "monthly",
) -> tuple[str, int]:
    """Set user plan and optionally grant the plan's monthly credits. Returns (plan, balance)."""
    plan_id = plan_id.lower().strip()
    catalog = plan_catalog()
    if plan_id not in catalog:
        raise HTTPException(status_code=400, detail="Unknown plan id")

    plan = catalog[plan_id]
    now = datetime.now(timezone.utc)
    previous = (user.plan or "free").lower()
    paid = plan_id != "free"
    user.plan = plan_id
    user.plan_period_start = now
    user.plan_billing = billing if paid else "monthly"
    if paid and previous == "free":
        user.paid_since = now  # a new subscription; credits from an earlier one roll over
        user.plan_cancelled_at = None
    elif not paid and previous != "free":
        user.plan_cancelled_at = now  # unused subscription credits stay for the grace period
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
            reason=f"Plan assign: {plan['name']}{billing_label(plan_id, billing)}{who}",
            service_key="plan_assign",
            ref_id=plan_id,
            plan_credits=plan_id != "free",
        )
    else:
        db.refresh(user)
        balance = get_or_create_wallet(db, user.id).balance
        db.commit()

    return plan_id, balance


def billing_label(plan_id: str, billing: str) -> str:
    """" (annual, $239.90 billed upfront)" for a paid annual plan, else ""."""
    price = plan_catalog()[plan_id]["annual_price_usd"]
    return f" (annual, ${price:,.2f} billed upfront)" if billing == "annual" and price else ""


def ensure_wallet_for_new_user(db: Session, user: User, *, is_seed_admin: bool = False) -> None:
    settings = get_settings()
    amount = settings.seed_admin_credits if is_seed_admin else signup_credits()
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
