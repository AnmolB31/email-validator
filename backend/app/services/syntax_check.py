import re
from dataclasses import dataclass

from email_validator import EmailNotValidError, validate_email

from app.config import get_settings


# Google allows only letters, numbers and dots in a Gmail username; anything after
# "+" is a free-form tag. So josé@, john_doe@ or john-doe@gmail.com can never exist.
_GMAIL_DOMAINS = frozenset({"gmail.com", "googlemail.com"})
_GMAIL_LOCAL = re.compile(r"[a-z0-9.]+(\+.*)?")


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
        if domain in _GMAIL_DOMAINS and not _GMAIL_LOCAL.fullmatch(local_part.lower()):
            return SyntaxResult(
                passed=False,
                normalized_email=None,
                local_part=None,
                domain=None,
                reason="Gmail addresses use only letters, numbers and dots before the @ "
                "(anything after + is a tag)",
            )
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
