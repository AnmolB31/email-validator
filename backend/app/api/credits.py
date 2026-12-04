from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.deps import get_current_user
from app.models import CreditLedger, User
from app.schemas import (
    CreditLedgerItem,
    CreditLedgerResponse,
    CreditPackInfo,
    CreditsMeResponse,
    PlanInfo,
    ServiceCatalogItem,
)
from app.services.credits import (
    get_or_create_wallet,
    maybe_refill_plan,
    pack_catalog,
    plan_catalog,
    pricing_catalog,
)
from app.services.service_access import SERVICE_CATALOG, get_user_grants

router = APIRouter(prefix="/api/v1/credits", tags=["credits"])


@router.get("/me", response_model=CreditsMeResponse)
def credits_me(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CreditsMeResponse:
    settings = get_settings()
    maybe_refill_plan(db, user)
    db.refresh(user)
    wallet = get_or_create_wallet(db, user.id)
    db.commit()
    packs = [
        CreditPackInfo(
            id=str(p["id"]),
            name=str(p["name"]),
            credits=int(p["credits"]),
            price_usd=float(p.get("price_usd") or 0),
            per_credit_usd=float(p.get("per_credit_usd") or 0),
            blurb=str(p.get("blurb") or ""),
            popular=bool(p.get("popular") or False),
        )
        for p in pack_catalog().values()
    ]
    plans = [
        PlanInfo(
            id=str(p["id"]),
            name=str(p["name"]),
            monthly_credits=int(p["monthly_credits"]),
            price_usd=float(p.get("price_usd") or 0),
            blurb=str(p.get("blurb") or ""),
            popular=bool(p.get("popular") or False),
            features=[str(f) for f in (p.get("features") or [])],
        )
        for p in plan_catalog().values()
    ]
    plan = (user.plan or "free").lower()
    if plan not in {"free", "starter", "growth", "business"}:
        plan = "free"
    grants = get_user_grants(user) if user.role != "admin" else {s["id"]: False for s in SERVICE_CATALOG}
    return CreditsMeResponse(
        balance=wallet.balance,
        plan=plan,  # type: ignore[arg-type]
        plan_period_start=user.plan_period_start,
        plan_period_days=settings.plan_period_days,
        refund_unknown=settings.credit_refund_unknown,
        prices=pricing_catalog(),
        packs=packs,
        plans=plans,
        service_grants=grants,
        service_catalog=[ServiceCatalogItem(**item) for item in SERVICE_CATALOG],
    )


@router.get("/ledger", response_model=CreditLedgerResponse)
def credits_ledger(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CreditLedgerResponse:
    maybe_refill_plan(db, user)
    wallet = get_or_create_wallet(db, user.id)
    db.commit()
    q = db.query(CreditLedger).filter(CreditLedger.user_id == user.id)
    total = q.count()
    rows = (
        q.order_by(CreditLedger.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return CreditLedgerResponse(
        items=[CreditLedgerItem.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        balance=wallet.balance,
    )
