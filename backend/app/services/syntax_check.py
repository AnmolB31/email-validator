import re
from dataclasses import dataclass

from email_validator import EmailNotValidError, validate_email

from app.config import get_settings


# Google allows only letters, numbers and dots in a Gmail username; anything after
# "+" is a free-form tag. So josé@, john_doe@ or john-doe@gmail.com can never exist.
_GMAIL_DOMAINS = frozenset({"gmail.com", "googlemail.com"})
_GMAIL_LOCAL = re.compile(r"[a-z0-9.]+(\+.*)?")
# The other big mailbox providers also allow - and _, but nothing else (no o'brien@, josé@)
_PLAIN_NAME_DOMAINS = frozenset(
    {
        "outlook.com", "hotmail.com", "live.com", "msn.com", "hotmail.co.uk", "outlook.in", "live.in",
        "yahoo.com", "yahoo.co.in", "yahoo.co.uk", "yahoo.in", "ymail.com", "rocketmail.com", "aol.com",
        "icloud.com", "me.com", "mac.com",
    }
)
_PLAIN_NAME_LOCAL = re.compile(r"[a-z0-9._-]+(\+.*)?")


def _impossible_name(local_part: str, domain: str) -> str | None:
    """Why this provider could never have issued this name, or None."""
    local = local_part.lower()
    if domain in _GMAIL_DOMAINS:
        if not _GMAIL_LOCAL.fullmatch(local):
            return (
                "Gmail addresses use only letters, numbers and dots before the @ "
                "(anything after + is a tag)"
            )
        name = local.split("+", 1)[0]
        # Dots are free to add, so they count only in the owner's favour
        if len(name) < 6 or len(name.replace(".", "")) > 30:
            return "Gmail addresses have 6 to 30 letters and numbers before the @"
    elif domain in _PLAIN_NAME_DOMAINS and not _PLAIN_NAME_LOCAL.fullmatch(local):
        return f"{domain} addresses use only letters, numbers, dots, - and _ before the @"
    return None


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
        impossible = _impossible_name(local_part, domain)
        if impossible:
            return SyntaxResult(
                passed=False,
                normalized_email=None,
                local_part=None,
                domain=None,
                reason=impossible,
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
