"""What happened when a customer really mailed an address: delivered or hard-bounced.

The only proof there is on domains that accept every address (catch-all, Yahoo),
where a mailbox check cannot tell real from fake. Customers send us the results of
their own campaigns; only a blind index of the address is kept, never the address.

By default a customer's results change that customer's own checks only. Set
DELIVERY_SHARED_MIN_ACCOUNTS to let results that several accounts agree on help
everyone (your terms and privacy policy must say so first).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import DeliveryResult
from app.services.privacy import blind_index
from app.services.syntax_check import check_syntax
from app.services.validator import ValidationResult

# How long a result says something about the mailbox today
FRESH_DAYS = {"delivered": 90, "hard_bounce": 180}
_CHUNK = 500


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def save(db: Session, user_id: int, results: list[tuple[str, str, datetime | None]]) -> int:
    """Keep the newest (email, outcome, when) per address. Returns how many were usable."""
    now = datetime.now(timezone.utc)
    newest: dict[str, tuple[datetime, str]] = {}
    usable = 0
    for email, outcome, when in results:
        syntax = check_syntax(email)
        if not syntax.passed or outcome not in FRESH_DAYS:
            continue
        usable += 1
        when = min(_aware(when), now) if when else now
        key = blind_index(syntax.normalized_email) or ""
        # Same moment: a bounce report is the later word
        if key not in newest or (when, outcome == "hard_bounce") >= (newest[key][0], newest[key][1] == "hard_bounce"):
            newest[key] = (when, outcome)

    keys = list(newest)
    for start in range(0, len(keys), _CHUNK):
        chunk = keys[start : start + _CHUNK]
        rows = {
            row.email_blind_index: row
            for row in db.query(DeliveryResult).filter(
                DeliveryResult.user_id == user_id, DeliveryResult.email_blind_index.in_(chunk)
            )
        }
        for key in chunk:
            when, outcome = newest[key]
            row = rows.get(key)
            if row is None:
                db.add(
                    DeliveryResult(
                        user_id=user_id, email_blind_index=key, outcome=outcome, occurred_at=when
                    )
                )
            elif when >= _aware(row.occurred_at):
                row.outcome, row.occurred_at = outcome, when
    db.commit()
    return usable


def load(db: Session, user_id: int | None, emails: list[str]) -> dict[str, str]:
    """{email: "delivered" | "hard_bounce"} for the addresses with a recent result."""
    if user_id is None:
        return {}
    shared_min = get_settings().delivery_shared_min_accounts
    query = db.query(DeliveryResult)
    if shared_min < 2:  # one account's results are never shown to another
        query = query.filter(DeliveryResult.user_id == user_id)
    if query.first() is None:
        return {}

    by_key: dict[str, str] = {}
    for email in emails:
        syntax = check_syntax(email)
        if syntax.passed and syntax.normalized_email:
            by_key[blind_index(syntax.normalized_email) or ""] = syntax.normalized_email.lower()

    now = datetime.now(timezone.utc)
    out: dict[str, str] = {}
    keys = list(by_key)
    for start in range(0, len(keys), _CHUNK):
        others: dict[str, list[str]] = {}
        own: dict[str, str] = {}
        for row in query.filter(DeliveryResult.email_blind_index.in_(keys[start : start + _CHUNK])):
            if now - _aware(row.occurred_at) > timedelta(days=FRESH_DAYS[row.outcome]):
                continue
            if row.user_id == user_id:
                own[row.email_blind_index] = row.outcome
            else:
                others.setdefault(row.email_blind_index, []).append(row.outcome)
        for key, outcomes in others.items():
            # One row per account; they must all agree
            if len(outcomes) >= shared_min and len(set(outcomes)) == 1:
                out[by_key[key]] = outcomes[0]
        for key, outcome in own.items():
            out[by_key[key]] = outcome
    return out


def apply(result: ValidationResult, history: dict[str, str]) -> ValidationResult:
    """Let a real delivery decide what the checks could not. A definite answer the mail
    server gave just now always wins over an older delivery result."""
    outcome = history.get((result.normalized_email or "").lower())
    if outcome is None or result.status == "invalid":
        return result
    if result.smtp_status == "accepted" and result.smtp_confident and result.catch_all is False:
        return result  # the mail server confirmed this mailbox just now
    if outcome == "hard_bounce":
        result.status, result.risk, result.confidence = "invalid", "high", "high"
        result.score = min(result.score, 10.0)
        result.send_recommendation = "do_not_send"
        result.sub_status = "previously_bounced"
        reason = "Mail to this address hard-bounced recently"
    elif result.disposable or result.role_based or result.did_you_mean:
        return result  # risky for a reason that a delivery does not change
    else:
        result.status, result.risk, result.confidence = "valid", "low", "high"
        result.score = max(result.score, 95.0)
        result.send_recommendation = "safe_to_send"
        result.sub_status = "previously_delivered"
        reason = "Mail to this address was delivered recently"
    result.score_reasons = [reason] + list(result.score_reasons)
    result.reason = reason
    return result
