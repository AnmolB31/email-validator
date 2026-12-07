"""Enterprise "Contact team" requests: store them and notify the sales inbox."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import EnterpriseInquiry, User
from app.schemas import EnterpriseInquiryCreate
from app.services.mailer import send_email

MAX_PER_DAY = 3

VOLUME_LABELS = {
    "2.25M-5M": "2.25M – 5M checks / month",
    "5M-10M": "5M – 10M checks / month",
    "10M-25M": "10M – 25M checks / month",
    "25M+": "More than 25M checks / month",
    "not_sure": "Not sure yet",
}


def create_inquiry(db: Session, user: User, payload: EnterpriseInquiryCreate) -> EnterpriseInquiry:
    since = datetime.now(timezone.utc) - timedelta(days=1)
    recent = (
        db.query(EnterpriseInquiry)
        .filter(EnterpriseInquiry.user_id == user.id, EnterpriseInquiry.created_at >= since)
        .count()
    )
    if recent >= MAX_PER_DAY:
        raise HTTPException(
            status_code=429,
            detail="You have already sent several requests today. Our team will get back to you.",
        )

    row = EnterpriseInquiry(
        user_id=user.id,
        name=payload.name,
        email=str(payload.email).lower(),
        company=payload.company,
        monthly_volume=payload.monthly_volume,
        message=payload.message,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    _notify_sales(row, user)
    return row


def _notify_sales(row: EnterpriseInquiry, user: User) -> None:
    settings = get_settings()
    to = settings.sales_contact_email.strip() or settings.seed_admin_email.strip()
    if not to:
        return
    text = "\n".join(
        [
            "New Enterprise request from the pricing page.",
            "",
            f"Name:     {row.name}",
            f"Email:    {row.email}",
            f"Company:  {row.company}",
            f"Volume:   {VOLUME_LABELS.get(row.monthly_volume, row.monthly_volume)}",
            f"Account:  {user.email} (user #{user.id}, plan {user.plan or 'free'})",
            "",
            "Message:",
            row.message or "(none)",
        ]
    )
    send_email(to, f"Enterprise request: {row.company}", text)
