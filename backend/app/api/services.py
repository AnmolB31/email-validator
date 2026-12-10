from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.responses import verify_response
from app.database import get_db
from app.deps import require_service
from app.models import User
from app.schemas import VerifyResponse
from app.services.activity import resolve_activity
from app.services import delivery_history
from app.services.address_rules import apply_rules, load_rules
from app.services.credits import charged, cost_for, refund_unknown
from app.services.deliverability import (
    check_blacklists,
    check_dmarc,
    check_email_auth,
    find_email_candidates,
)
from app.services.persistence import save_verification
from app.services.validator import validate_email_address

router = APIRouter(prefix="/api/v1/services", tags=["services"])


class DomainRequest(BaseModel):
    domain: str = Field(..., min_length=1, max_length=253)


class ServerTestRequest(DomainRequest):
    dkim_selector: str | None = Field(
        default=None,
        max_length=63,
        description="Your DKIM selector (e.g. 'google', 'selector1'). Omit to try common selectors.",
    )


class TargetRequest(BaseModel):
    target: str = Field(..., min_length=1, max_length=253)


class FinderRequest(BaseModel):
    first_name: str = Field(..., min_length=1, max_length=80)
    last_name: str = Field(..., min_length=1, max_length=80)
    domain: str = Field(..., min_length=1, max_length=253)


class ActivityRequest(BaseModel):
    email: str = Field(..., min_length=1, max_length=320)


class ScoringRequest(BaseModel):
    email: str = Field(..., min_length=1, max_length=320)


def _ok_or_400(result: dict, fallback: str) -> dict:
    """Raise 400 for a failed check; ``charged`` then refunds the credit."""
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error") or fallback)
    return result


@router.post("/scoring", response_model=VerifyResponse)
def email_scoring(
    payload: ScoringRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_service("scoring")),
) -> VerifyResponse:
    email = (payload.email or "").strip()
    if not email:
        raise HTTPException(status_code=400, detail="Email address is required")

    cost = cost_for("scoring")
    with charged(db, user, cost, service_key="scoring", reason="Email scoring"):
        result = delivery_history.apply(
            validate_email_address(email), delivery_history.load(db, user.id, [email])
        )
        result = apply_rules(result, load_rules(db, user.id))
        save_verification(db, result, user_id=user.id)

    if result.status == "unknown":
        refund_unknown(
            db,
            user,
            cost,
            reason="Refund: unknown scoring result",
            ref_id=result.normalized_email or result.email,
        )
    return verify_response(result)


@router.post("/server-test")
def server_test(
    payload: ServerTestRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_service("server_test")),
):
    with charged(db, user, cost_for("server_test"), service_key="server_test", reason="Email server test"):
        return _ok_or_400(check_email_auth(payload.domain, payload.dkim_selector), "Invalid domain")


@router.post("/dmarc")
def dmarc_monitor(
    payload: DomainRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_service("dmarc")),
):
    with charged(db, user, cost_for("dmarc"), service_key="dmarc", reason="DMARC check"):
        return _ok_or_400(check_dmarc(payload.domain), "Invalid domain")


@router.post("/blacklist")
def blacklist_monitor(
    payload: TargetRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_service("blacklist")),
):
    with charged(db, user, cost_for("blacklist"), service_key="blacklist", reason="Blacklist check"):
        return _ok_or_400(check_blacklists(payload.target), "Invalid target")


@router.post("/finder")
def email_finder(
    payload: FinderRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_service("finder")),
):
    with charged(db, user, cost_for("finder"), service_key="finder", reason="Email finder"):
        return _ok_or_400(
            find_email_candidates(payload.first_name, payload.last_name, payload.domain),
            "Invalid input",
        )


@router.post("/activity")
def email_activity(
    payload: ActivityRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_service("activity")),
):
    with charged(db, user, cost_for("activity"), service_key="activity", reason="Email activity"):
        return resolve_activity(db, payload.email)
