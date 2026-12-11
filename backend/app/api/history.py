from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_end_user
from app.models import User, Verification
from app.schemas import HistoryItem, HistoryResponse
from app.services.persistence import verification_to_history_item
from app.services.privacy import blind_index
from app.services.tenancy import apply_owner_scope, customer_data_since

router = APIRouter(prefix="/api/v1", tags=["history"])


@router.get("/history", response_model=HistoryResponse)
def get_history(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: str | None = Query(None),
    status: str | None = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(require_end_user),
) -> HistoryResponse:
    query = apply_owner_scope(db.query(Verification), user, Verification.user_id).filter(
        Verification.created_at >= customer_data_since()
    )

    if status:
        query = query.filter(Verification.status == status.lower())

    if search:
        # Encrypted emails are not ILIKE-searchable — use blind index (exact normalized match)
        term = search.strip().lower()
        idx = blind_index(term)
        query = query.filter(Verification.email_blind_index == idx)

    total = query.with_entities(func.count(Verification.id)).scalar() or 0
    rows = (
        query.order_by(Verification.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    items = [HistoryItem(**verification_to_history_item(row)) for row in rows]
    return HistoryResponse(items=items, total=total, page=page, page_size=page_size)
