from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.deps import get_current_user
from app.models import CreditLedger, User
from app.schemas import (
    EnterpriseInquiryCreate,
    EnterpriseInquiryResponse,
    CreditLedgerItem,
    CreditLedgerResponse,
    CreditPackInfo,
    ComparisonRow,
    CreditsMeResponse,
    EnterpriseOffer,
    PlanInfo,
    PublicCatalogResponse,
    ServiceCatalogItem,
)
from app.services.credits import (
    PLAN_COMPARISON_ROWS,
    PLAN_IDS,
    bulk_row_limit,
    enterprise_offer,
    get_or_create_wallet,
    maybe_refill_plan,
    pack_catalog,
    plan_catalog,
    plan_credits_expire_at,
    pricing_catalog,
)
from app.services.enterprise import create_inquiry
from app.services.fx_rates import get_usd_rates
from app.services.service_access import SERVICE_CATALOG, get_user_grants

router = APIRouter(prefix="/api/v1/credits", tags=["credits"])


def _packs() -> list[CreditPackInfo]:
    return [
        CreditPackInfo(
            id=str(p["id"]),
            name=str(p["name"]),
            credits=int(p["credits"]),
            price_usd=float(p.get("price_usd") or 0),
            price_per_1000_usd=float(p.get("price_per_1000_usd") or 0),
            blurb=str(p.get("blurb") or ""),
            popular=bool(p.get("popular") or False),
        )
        for p in pack_catalog().values()
    ]


def _plans() -> list[PlanInfo]:
    return [
        PlanInfo(
            id=str(p["id"]),
            name=str(p["name"]),
            monthly_credits=int(p["monthly_credits"]),
            price_usd=float(p.get("price_usd") or 0),
            annual_price_usd=float(p.get("annual_price_usd") or 0),
            price_per_1000_usd=p.get("price_per_1000_usd"),
            includes=[str(k) for k in (p.get("includes") or [])],
            support=str(p.get("support") or ""),
            blurb=str(p.get("blurb") or ""),
            popular=bool(p.get("popular") or False),
            features=[str(f) for f in (p.get("features") or [])],
        )
        for p in plan_catalog().values()
    ]


@router.get("/catalog", response_model=PublicCatalogResponse)
def public_catalog() -> PublicCatalogResponse:
    """Public: plans and packs with current prices, for the website's pricing section."""
    return PublicCatalogResponse(
        refund_unknown=get_settings().credit_refund_unknown,
        packs=_packs(),
        plans=_plans(),
        enterprise=EnterpriseOffer(**enterprise_offer()),
        comparison_rows=[ComparisonRow(key=k, label=label) for k, label in PLAN_COMPARISON_ROWS],
    )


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
    packs, plans = _packs(), _plans()
    plan = (user.plan or "free").lower()
    if plan not in PLAN_IDS:
        plan = "free"
    grants = get_user_grants(user) if user.role != "admin" else {s["id"]: False for s in SERVICE_CATALOG}
    return CreditsMeResponse(
        balance=wallet.balance,
        plan=plan,  # type: ignore[arg-type]
        plan_period_start=user.plan_period_start,
        plan_period_days=settings.plan_period_days,
        plan_credits=wallet.plan_balance,
        plan_credits_expire_at=plan_credits_expire_at(user) if wallet.plan_balance else None,
        bulk_max_rows=bulk_row_limit(db, user),
        refund_unknown=settings.credit_refund_unknown,
        prices=pricing_catalog(),
        packs=packs,
        plans=plans,
        enterprise=EnterpriseOffer(**enterprise_offer()),
        comparison_rows=[ComparisonRow(key=k, label=label) for k, label in PLAN_COMPARISON_ROWS],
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


@router.post(
    "/enterprise-inquiry",
    response_model=EnterpriseInquiryResponse,
    status_code=status.HTTP_201_CREATED,
)
def enterprise_inquiry(
    payload: EnterpriseInquiryCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EnterpriseInquiryResponse:
    row = create_inquiry(db, user, payload)
    return EnterpriseInquiryResponse(
        id=row.id, message="Thanks! Our team will contact you shortly."
    )


@router.get("/fx-rates")
def fx_rates() -> dict:
    """Public: live USD exchange rates for showing approximate local prices."""
    rates = get_usd_rates()
    if rates is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Exchange rates are unavailable")
    return rates
