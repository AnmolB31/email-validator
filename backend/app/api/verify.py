from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_service
from app.models import User
from app.api.responses import verify_response
from app.schemas import (
    BatchVerifyRequest,
    BatchVerifyResponse,
    VerifyRequest,
    VerifyResponse,
)
from app.services.credits import charged, cost_for, refund_unknown
from app.services import delivery_history
from app.services.address_rules import apply_rules, load_rules
from app.services.bulk_engine import BulkEngine
from app.services.bulk_input import dedupe
from app.services.bulk_results import result_to_row
from app.services.persistence import add_verifications, save_verification
from app.config import get_settings
from app.services.validator import validate_email_address

router = APIRouter(prefix="/api/v1", tags=["verify"])


@router.post("/verify", response_model=VerifyResponse)
def verify_email(
    payload: VerifyRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_service("verify")),
) -> VerifyResponse:
    email = (payload.email or "").strip()
    if not email:
        raise HTTPException(status_code=400, detail="Email address is required")

    cost = cost_for("verify")
    with charged(db, user, cost, service_key="verify", reason="Single email verify"):
        result = delivery_history.apply(
            validate_email_address(email), delivery_history.load(db, user.id, [email])
        )
        result = apply_rules(result, load_rules(db, user.id))
        save_verification(db, result, user_id=user.id)

    # Fair billing: inconclusive results are free
    if result.status == "unknown":
        refund_unknown(
            db,
            user,
            cost,
            reason="Refund: unknown verify result",
            ref_id=result.normalized_email or result.email,
        )

    return verify_response(result)


@router.post("/verify/batch", response_model=BatchVerifyResponse)
def verify_batch(
    payload: BatchVerifyRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_service("verify")),
) -> BatchVerifyResponse:
    """Verify up to BATCH_MAX_EMAILS addresses in one call (synchronous, ~30 s max)."""
    settings = get_settings()
    emails = dedupe([e for e in payload.emails if e and e.strip()])
    if not emails:
        raise HTTPException(status_code=400, detail="Provide at least one email address")
    if len(emails) > settings.batch_max_emails:
        raise HTTPException(
            status_code=400,
            detail=f"At most {settings.batch_max_emails} emails per batch; use /bulk for more",
        )

    unit = cost_for("verify")
    with charged(
        db,
        user,
        unit * len(emails),
        service_key="verify",
        reason=f"Batch verify {len(emails)} email(s)",
    ):
        engine = BulkEngine(
            settings=settings.model_copy(update={"bulk_smtp_time_budget_seconds": 25}),
            rules=load_rules(db, user.id),
            history=delivery_history.load(db, user.id, emails),
        )
        results = [None] * len(emails)
        for batch in engine.run(emails):
            for idx, result in batch:
                results[idx] = result
        final = [r for r in results if r is not None]
        add_verifications(db, final, user_id=user.id)
        db.commit()

    unknown = sum(1 for r in final if r.status == "unknown")
    if unknown:
        refund_unknown(db, user, unit * unknown, reason=f"Refund: {unknown} unknown batch result(s)")

    counts = {k: sum(1 for r in final if r.status == k) for k in ("valid", "invalid", "risky", "unknown")}
    return BatchVerifyResponse(
        total=len(final),
        counts=counts,
        results=[result_to_row(r) for r in final],
    )
