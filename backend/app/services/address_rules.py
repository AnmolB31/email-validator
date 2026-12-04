"""Per-user allow / block lists applied on top of the validation result."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models import AddressRule
from app.services.validator import ValidationResult


@dataclass(frozen=True)
class UserRules:
    allow: frozenset[str]
    block: frozenset[str]

    def __bool__(self) -> bool:
        return bool(self.allow or self.block)


EMPTY_RULES = UserRules(frozenset(), frozenset())


def normalize_rule_value(value: str) -> str:
    v = (value or "").strip().lower().rstrip(".")
    if v.startswith("@"):
        v = v[1:]
    return v


def load_rules(db: Session, user_id: int | None) -> UserRules:
    if user_id is None:
        return EMPTY_RULES
    rows = db.query(AddressRule.kind, AddressRule.value).filter(AddressRule.user_id == user_id).all()
    if not rows:
        return EMPTY_RULES
    return UserRules(
        allow=frozenset(v for k, v in rows if k == "allow"),
        block=frozenset(v for k, v in rows if k == "block"),
    )


def match_rule(rules: UserRules, email: str) -> str | None:
    """Return 'block' / 'allow' / None. Exact address beats domain; block beats allow."""
    if not rules:
        return None
    e = (email or "").strip().lower()
    domain = e.rsplit("@", 1)[-1] if "@" in e else ""
    for key in (e, domain):
        if not key:
            continue
        if key in rules.block:
            return "block"
        if key in rules.allow:
            return "allow"
    return None


def apply_rules(result: ValidationResult, rules: UserRules) -> ValidationResult:
    kind = match_rule(rules, result.normalized_email or result.email)
    if kind is None:
        return result
    if kind == "block":
        result.status = "invalid"
        result.risk = "high"
        result.score = 0.0
        result.send_recommendation = "do_not_send"
        result.sub_status = "blocked_by_your_list"
        result.confidence = "high"
        result.score_reasons = ["On your block list"] + list(result.score_reasons)
    else:
        result.status = "valid"
        result.risk = "low"
        result.score = max(result.score, 95.0)
        result.send_recommendation = "safe_to_send"
        result.sub_status = "allowed_by_your_list"
        result.confidence = "high"
        result.score_reasons = ["On your allow list"] + list(result.score_reasons)
    result.reason = result.score_reasons[0]
    return result
