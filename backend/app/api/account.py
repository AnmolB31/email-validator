"""Account self-service: API keys and allow / block lists."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_end_user
from app.models import AddressRule, ApiKey, DeliveryResult, User
from app.services import delivery_history
from app.services.address_rules import normalize_rule_value
from app.services.api_keys import MAX_ACTIVE_KEYS, create_api_key

router = APIRouter(prefix="/api/v1/account", tags=["account"])

MAX_RULES = 5000
_DOMAIN_RE = re.compile(r"^(?=.{3,253}$)([a-z0-9-]{1,63}\.)+[a-z]{2,63}$")
_EMAIL_RE = re.compile(r"^[^@\s]{1,64}@([a-z0-9-]{1,63}\.)+[a-z]{2,63}$")


# --- API keys ---------------------------------------------------------------


class ApiKeyCreate(BaseModel):
    name: str = Field(default="API key", max_length=80)


class ApiKeyOut(BaseModel):
    id: int
    name: str
    prefix: str
    created_at: datetime
    last_used_at: datetime | None = None
    revoked: bool = False


class ApiKeyCreated(ApiKeyOut):
    key: str
    note: str = "Copy this key now — it will not be shown again."


def _key_out(row: ApiKey) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "prefix": row.prefix,
        "created_at": row.created_at,
        "last_used_at": row.last_used_at,
        "revoked": row.revoked_at is not None,
    }


def _require_session(request: Request) -> None:
    # Keys can only be managed from a signed-in session, never with another key
    if getattr(request.state, "auth_via_api_key", False):
        raise HTTPException(status_code=403, detail="Manage API keys from the dashboard")


@router.get("/api-keys", response_model=list[ApiKeyOut])
def list_api_keys(
    db: Session = Depends(get_db), user: User = Depends(require_end_user)
) -> list[dict]:
    rows = (
        db.query(ApiKey)
        .filter(ApiKey.user_id == user.id, ApiKey.revoked_at.is_(None))
        .order_by(ApiKey.created_at.desc())
        .all()
    )
    return [_key_out(r) for r in rows]


@router.post("/api-keys", response_model=ApiKeyCreated, status_code=201)
def create_key(
    payload: ApiKeyCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_end_user),
) -> dict:
    _require_session(request)
    active = (
        db.query(ApiKey)
        .filter(ApiKey.user_id == user.id, ApiKey.revoked_at.is_(None))
        .count()
    )
    if active >= MAX_ACTIVE_KEYS:
        raise HTTPException(
            status_code=400, detail=f"You can have at most {MAX_ACTIVE_KEYS} active API keys"
        )
    row, raw = create_api_key(db, user, payload.name)
    return {**_key_out(row), "key": raw}


@router.delete("/api-keys/{key_id}", status_code=204, response_class=Response, response_model=None)
def revoke_key(
    key_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_end_user),
) -> None:
    _require_session(request)
    row = db.query(ApiKey).filter(ApiKey.id == key_id, ApiKey.user_id == user.id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="API key not found")
    if row.revoked_at is None:
        row.revoked_at = datetime.now(timezone.utc)
        db.commit()


# --- Allow / block list -------------------------------------------------------


class RuleCreate(BaseModel):
    value: str = Field(..., min_length=3, max_length=320)
    kind: Literal["allow", "block"]


class RuleOut(BaseModel):
    id: int
    value: str
    kind: str
    target: str
    created_at: datetime


def _rule_out(row: AddressRule) -> dict:
    return {
        "id": row.id,
        "value": row.value,
        "kind": row.kind,
        "target": "email" if "@" in row.value else "domain",
        "created_at": row.created_at,
    }


@router.get("/rules", response_model=list[RuleOut])
def list_rules(db: Session = Depends(get_db), user: User = Depends(require_end_user)) -> list[dict]:
    rows = (
        db.query(AddressRule)
        .filter(AddressRule.user_id == user.id)
        .order_by(AddressRule.created_at.desc())
        .all()
    )
    return [_rule_out(r) for r in rows]


@router.post("/rules", response_model=RuleOut, status_code=201)
def add_rule(
    payload: RuleCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_end_user),
) -> dict:
    value = normalize_rule_value(payload.value)
    if not (_EMAIL_RE.match(value) or _DOMAIN_RE.match(value)):
        raise HTTPException(status_code=400, detail="Enter an email address or a domain")
    existing = (
        db.query(AddressRule)
        .filter(AddressRule.user_id == user.id, AddressRule.value == value)
        .first()
    )
    if existing:
        existing.kind = payload.kind
        db.commit()
        db.refresh(existing)
        return _rule_out(existing)
    if db.query(AddressRule).filter(AddressRule.user_id == user.id).count() >= MAX_RULES:
        raise HTTPException(status_code=400, detail=f"List limit of {MAX_RULES} entries reached")
    row = AddressRule(user_id=user.id, kind=payload.kind, value=value)
    db.add(row)
    db.commit()
    db.refresh(row)
    return _rule_out(row)


@router.delete("/rules/{rule_id}", status_code=204, response_class=Response, response_model=None)
def delete_rule(
    rule_id: int, db: Session = Depends(get_db), user: User = Depends(require_end_user)
) -> None:
    row = (
        db.query(AddressRule)
        .filter(AddressRule.id == rule_id, AddressRule.user_id == user.id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Entry not found")
    db.delete(row)
    db.commit()


# --- Delivery results (bounces and deliveries from the customer's own mail) -------


class DeliveryResultIn(BaseModel):
    email: str = Field(..., min_length=3, max_length=320)
    # A soft bounce is temporary and says nothing about the mailbox: accepted, not kept
    result: Literal["delivered", "hard_bounce", "soft_bounce"]
    occurred_at: datetime | None = None


class DeliveryResultsIn(BaseModel):
    results: list[DeliveryResultIn] = Field(..., min_length=1, max_length=5000)


class DeliveryResultsSummary(BaseModel):
    delivered: int = 0
    hard_bounce: int = 0


class DeliveryResultsSaved(DeliveryResultsSummary):
    saved: int
    ignored: int


def _delivery_summary(db: Session, user: User) -> dict[str, int]:
    rows = (
        db.query(DeliveryResult.outcome, func.count(DeliveryResult.id))
        .filter(DeliveryResult.user_id == user.id)
        .group_by(DeliveryResult.outcome)
        .all()
    )
    return {outcome: int(count) for outcome, count in rows}


@router.get("/delivery-results", response_model=DeliveryResultsSummary)
def delivery_results_summary(
    db: Session = Depends(get_db), user: User = Depends(require_end_user)
) -> dict:
    return _delivery_summary(db, user)


@router.post("/delivery-results", response_model=DeliveryResultsSaved)
def add_delivery_results(
    payload: DeliveryResultsIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_end_user),
) -> dict:
    saved = delivery_history.save(
        db, user.id, [(r.email, r.result, r.occurred_at) for r in payload.results]
    )
    return {**_delivery_summary(db, user), "saved": saved, "ignored": len(payload.results) - saved}


@router.delete("/delivery-results", status_code=204, response_class=Response, response_model=None)
def clear_delivery_results(
    db: Session = Depends(get_db), user: User = Depends(require_end_user)
) -> None:
    db.query(DeliveryResult).filter(DeliveryResult.user_id == user.id).delete(
        synchronize_session=False
    )
    db.commit()
