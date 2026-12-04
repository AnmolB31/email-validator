from dataclasses import dataclass

from email_validator import EmailNotValidError, validate_email

from app.config import get_settings


@dataclass
class SyntaxResult:
    passed: bool
    normalized_email: str | None
    local_part: str | None
    domain: str | None
    reason: str | None


def check_syntax(raw_email: str) -> SyntaxResult:
    settings = get_settings()
    email = (raw_email or "").strip()

    if not email:
        return SyntaxResult(
            passed=False,
            normalized_email=None,
            local_part=None,
            domain=None,
            reason="Email address is empty",
        )

    if len(email) > settings.max_email_length:
        return SyntaxResult(
            passed=False,
            normalized_email=None,
            local_part=None,
            domain=None,
            reason=f"Email exceeds maximum length of {settings.max_email_length} characters",
        )

    try:
        result = validate_email(email, check_deliverability=False)
        normalized = result.normalized
        local_part = result.local_part
        domain = result.domain.lower()
        return SyntaxResult(
            passed=True,
            normalized_email=normalized,
            local_part=local_part,
            domain=domain,
            reason=None,
        )
    except EmailNotValidError as exc:
        return SyntaxResult(
            passed=False,
            normalized_email=None,
            local_part=None,
            domain=None,
            reason=str(exc),
        )
