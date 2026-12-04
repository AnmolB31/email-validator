"""Inbound ESP engagement webhooks (opens/clicks/replies)."""

from __future__ import annotations

import hmac
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.services.activity import record_engagement_event

router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])


class EngagementWebhookEvent(BaseModel):
    email: EmailStr
    event_type: str = Field(..., min_length=3, max_length=32)
    occurred_at: datetime | None = None
    source: str = Field(default="webhook", max_length=64)
    meta: dict | None = None


class EngagementWebhookBatch(BaseModel):
    events: list[EngagementWebhookEvent] = Field(..., min_length=1, max_length=200)


def _assert_webhook_secret(
    authorization: str | None,
    x_webhook_secret: str | None,
) -> None:
    settings = get_settings()
    expected = settings.engagement_webhook_secret
    provided = None
    if authorization and authorization.lower().startswith("bearer "):
        provided = authorization.split(" ", 1)[1].strip()
    elif x_webhook_secret:
        provided = x_webhook_secret.strip()
    if not provided or not expected or not hmac.compare_digest(
        provided.encode("utf-8"), expected.encode("utf-8")
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid webhook secret",
        )


@router.post("/engagement")
def ingest_engagement(
    payload: EngagementWebhookBatch,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
    x_webhook_secret: str | None = Header(default=None),
):
    """Ingest ESP engagement events.

    Wire SendGrid/Mailgun/SES event webhooks (or a Zapier bridge) to this endpoint.
    Auth: `Authorization: Bearer <ENGAGEMENT_WEBHOOK_SECRET>` or `X-Webhook-Secret`.
    """
    _assert_webhook_secret(authorization, x_webhook_secret)
    saved = 0
    errors: list[str] = []
    for item in payload.events:
        try:
            occurred = item.occurred_at
            if occurred and occurred.tzinfo is None:
                occurred = occurred.replace(tzinfo=timezone.utc)
            record_engagement_event(
                db,
                email=str(item.email),
                event_type=item.event_type,
                source=item.source,
                occurred_at=occurred,
                meta=item.meta,
            )
            saved += 1
        except ValueError as exc:
            errors.append(str(exc))
    return {"ok": True, "saved": saved, "errors": errors}
