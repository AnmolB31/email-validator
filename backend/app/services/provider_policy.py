"""Provider-aware SMTP policy for honest POC results.

Major mailbox providers routinely reject or greylist SMTP RCPT probes from
residential/corporate IPs. That is anti-abuse behavior — not proof the mailbox
does not exist. Treating those rejects as Invalid produces misleading scores
(e.g. any *@gmail.com → ~55 / Invalid).
"""

import re
from functools import lru_cache

# Domains where SMTP recipient probing is unreliable for existence checks.
MAJOR_MAILBOX_PROVIDERS = frozenset(
    {
        "gmail.com",
        "googlemail.com",
        "outlook.com",
        "hotmail.com",
        "live.com",
        "msn.com",
        "yahoo.com",
        "yahoo.co.in",
        "yahoo.co.uk",
        "ymail.com",
        "icloud.com",
        "me.com",
        "mac.com",
        "aol.com",
        "protonmail.com",
        "proton.me",
        "zoho.com",
        "zohomail.com",
        "gmx.com",
        "gmx.net",
        "mail.com",
        "yandex.com",
        "yandex.ru",
        "qq.com",
        "163.com",
        "126.com",
        "rediffmail.com",
    }
)

# Phrases that often mean "anti-spam / policy", not "user does not exist".
POLICY_REJECT_HINTS = (
    "blocked",
    "not allowed",
    "relay",
    "spam",
    "policy",
    "blacklist",
    "blacklisted",
    "denied",
    "rejected for policy",
    "access denied",
    "client host",
    "suspicious",
    "rate limit",
    "too many",
    "try again later",
    "greylist",
    "greylisted",
    "service unavailable",
    "unimplemented",
    "authentication required",
    "sender rejected",
    "bad sender",
)

# Phrases that more strongly suggest the mailbox itself is unknown.
MAILBOX_UNKNOWN_HINTS = (
    "user unknown",
    "unknown user",
    "no such user",
    "mailbox not found",
    "no mailbox",
    "user not found",
    "recipient not found",
)


@lru_cache
def is_major_mailbox_provider(domain: str | None) -> bool:
    if not domain:
        return False
    return domain.strip().lower().rstrip(".") in MAJOR_MAILBOX_PROVIDERS


def classify_smtp_reject_text(message: str | None) -> str:
    """Return 'policy', 'mailbox_unknown', or 'ambiguous' for a 5xx response body."""
    text = (message or "").lower()
    if any(hint in text for hint in POLICY_REJECT_HINTS):
        return "policy"
    if re.search(r"\b5\.1\.1\b", text) or any(hint in text for hint in MAILBOX_UNKNOWN_HINTS):
        return "mailbox_unknown"
    return "ambiguous"


_SECOND_LEVEL = {"co", "com", "net", "org", "gov", "ac", "edu"}


def mx_provider_key(mx_host: str | None) -> str:
    """Registrable domain of an MX host: aspmx.l.google.com -> google.com,
    x.mail.protection.outlook.com -> outlook.com, mx1.zoho.co.in -> zoho.co.in."""
    parts = [p for p in (mx_host or "").lower().rstrip(".").split(".") if p]
    if len(parts) <= 2:
        return ".".join(parts) or "unknown"
    if parts[-2] in _SECOND_LEVEL and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])
