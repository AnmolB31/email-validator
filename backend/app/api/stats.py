from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_end_user
from app.models import User, Verification
from app.schemas import HistoryItem, StatsResponse
from app.services.persistence import verification_to_history_item
from app.services.tenancy import apply_owner_scope

router = APIRouter(prefix="/api/v1", tags=["stats"])


@router.get("/stats", response_model=StatsResponse)
def get_stats(
    db: Session = Depends(get_db),
    user: User = Depends(require_end_user),
) -> StatsResponse:
    base = apply_owner_scope(db.query(Verification), user, Verification.user_id)

    # One aggregate query instead of loading rows into Python: users with a
    # few 50k-row bulk jobs would otherwise pull hundreds of thousands of rows.
    status_counts = {
        status: count
        for status, count in base.with_entities(
            Verification.status, func.count(Verification.id)
        ).group_by(Verification.status)
    }
    valid_count = int(status_counts.get("valid", 0))
    invalid_count = int(status_counts.get("invalid", 0))
    risky_count = int(status_counts.get("risky", 0))
    unknown_count = int(status_counts.get("unknown", 0))
    total = int(sum(status_counts.values()))

    def pct(n: int) -> float:
        return round((n / total) * 100, 1) if total else 0.0

    if total == 0:
        list_health_score = 0.0
        list_health_label = "no_data"
    else:
        list_health_score = round(
            (valid_count * 100 + risky_count * 55 + unknown_count * 40 + invalid_count * 0) / total,
            1,
        )
        if list_health_score >= 85:
            list_health_label = "excellent"
        elif list_health_score >= 70:
            list_health_label = "good"
        elif list_health_score >= 50:
            list_health_label = "fair"
        else:
            list_health_label = "needs_cleaning"

    recent_q = apply_owner_scope(db.query(Verification), user, Verification.user_id)
    recent_rows = recent_q.order_by(Verification.created_at.desc()).limit(10).all()
    recent = [HistoryItem(**verification_to_history_item(row)) for row in recent_rows]

    since = (datetime.now(timezone.utc) - timedelta(days=13)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    if db.get_bind().dialect.name == "postgresql":
        day_expr = func.to_char(func.timezone("UTC", Verification.created_at), "YYYY-MM-DD")
    else:  # SQLite stores the UTC wall-clock time as text
        day_expr = func.date(Verification.created_at)
    activity_rows = (
        apply_owner_scope(
            db.query(day_expr, Verification.status, func.count(Verification.id)).filter(
                Verification.created_at >= since
            ),
            user,
            Verification.user_id,
        )
        .group_by(day_expr, Verification.status)
        .all()
    )

    buckets: dict[str, dict[str, int]] = defaultdict(
        lambda: {"valid": 0, "invalid": 0, "risky": 0, "unknown": 0, "total": 0}
    )
    for day, status, count in activity_rows:
        key = str(day)[:10]
        buckets[key][status] = buckets[key].get(status, 0) + int(count)
        buckets[key]["total"] += int(count)

    activity = []
    for i in range(14):
        day = (since + timedelta(days=i)).strftime("%Y-%m-%d")
        data = buckets.get(day, {"valid": 0, "invalid": 0, "risky": 0, "unknown": 0, "total": 0})
        activity.append({"date": day, **data})

    return StatsResponse(
        total_verified=total,
        valid_count=valid_count,
        invalid_count=invalid_count,
        risky_count=risky_count,
        unknown_count=unknown_count,
        valid_percent=pct(valid_count),
        invalid_percent=pct(invalid_count),
        risky_percent=pct(risky_count),
        unknown_percent=pct(unknown_count),
        list_health_score=list_health_score,
        list_health_label=list_health_label,
        recent=recent,
        activity=activity,
    )
