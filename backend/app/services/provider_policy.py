"""Provider-aware SMTP policy: how to read a mail server's answer honestly.

Two kinds of provider need special handling:

* **Probe-blocking providers** (Gmail, Outlook.com, …) reject or throttle RCPT
  probes from IPs without a sending reputation. That is anti-abuse behaviour,
  not proof the mailbox does not exist. They are not probed unless the
  operator opts in (SMTP_PROBE_MAJOR_PROVIDERS) from a clean, PTR-matched IP.
* **Accept-all providers** (Yahoo, AOL and ISPs hosted on Yahoo's mail
  platform) answer 250 OK to *every* RCPT and bounce unknown users only after
  DATA. A "250 accepted" from them means nothing, so they are never probed.

Reply classification uses the RFC 3463 enhanced status code first (5.1.1 =
bad mailbox, 5.2.2 = mailbox full, 5.7.x = policy, …), then provider-specific
phrases, then generic keywords. A keyword must never override a clear code.
"""

import re
from functools import lru_cache

# Domains where SMTP recipient probing is unreliable for existence checks.
MAJOR_MAILBOX_PROVIDERS = frozenset(
    {
        "gmail.com", "googlemail.com",
        "outlook.com", "hotmail.com", "live.com", "msn.com", "passport.com",
        "hotmail.co.uk", "hotmail.fr", "hotmail.de", "hotmail.it", "hotmail.es",
        "live.co.uk", "live.in", "outlook.in", "outlook.fr", "outlook.de",
        "icloud.com", "me.com", "mac.com",
        "protonmail.com", "proton.me", "pm.me", "protonmail.ch",
        "zoho.com", "zohomail.com", "zohomail.in",
        "gmx.com", "gmx.net", "gmx.de", "web.de", "mail.com",
        "yandex.com", "yandex.ru", "ya.ru",
        "qq.com", "163.com", "126.com", "sina.com",
        "rediffmail.com", "mail.ru", "inbox.ru", "list.ru", "bk.ru",
        "fastmail.com", "hey.com", "tutanota.com", "tuta.io",
    }
)

# Consumer mail systems that share one set of mail servers across these domains
_SHARED_MAIL_SYSTEMS = (
    frozenset(
        {
            "outlook.com", "hotmail.com", "live.com", "msn.com", "passport.com",
            "hotmail.co.uk", "hotmail.fr", "hotmail.de", "hotmail.it", "hotmail.es",
            "live.co.uk", "live.in", "outlook.in", "outlook.fr", "outlook.de",
        }
    ),
    frozenset({"gmx.com", "gmx.net", "gmx.de", "web.de"}),
)


def same_mailbox_provider(a: str, b: str) -> bool:
    a, b = a.strip().lower().rstrip("."), b.strip().lower().rstrip(".")
    return a == b or any(a in system and b in system for system in _SHARED_MAIL_SYSTEMS)


# RCPT TO is accepted for any local part; result is meaningless. Never probe.
ACCEPT_ALL_PROVIDERS = frozenset(
    {
        "yahoo.com", "yahoo.co.in", "yahoo.co.uk", "yahoo.ca", "yahoo.com.au",
        "yahoo.fr", "yahoo.de", "yahoo.es", "yahoo.it", "yahoo.co.jp",
        "yahoo.com.br", "yahoo.com.mx", "yahoo.com.sg", "yahoo.in",
        "ymail.com", "rocketmail.com",
        "aol.com", "aim.com", "aol.co.uk", "love.com", "games.com", "wow.com",
        "verizon.net", "att.net", "sbcglobal.net", "bellsouth.net",
        "frontier.com", "rogers.com", "sky.com",
    }
)

# MX infrastructure with the same accept-all behaviour (registrable domain).
ACCEPT_ALL_MX_PROVIDERS = frozenset({"yahoodns.net"})

# Strong evidence the refusal is about *us* (IP / reputation / rate), not the
# mailbox. These win even over a mailbox-looking code.
STRONG_POLICY_HINTS = (
    "spamhaus", "blocklist", "blacklist", "blocked using", "listed at",
    "client host", "your ip", "ip address", "reputation", "rbl",
    "rate limit", "too many", "try again later", "greylist", "greylisted",
    "reverse dns", "ptr record", "helo", "sender verify", "authentication required",
)

# Phrases that, on their own, mean "anti-spam / policy" (checked after codes).
POLICY_REJECT_HINTS = STRONG_POLICY_HINTS + (
    "blocked", "not allowed", "relay", "spam", "policy",
    "rejected for policy", "suspicious", "service unavailable",
    "unimplemented", "sender rejected", "bad sender", "denied",
)

# Phrases that mean the mailbox does not exist.
MAILBOX_UNKNOWN_HINTS = (
    "user unknown", "unknown user", "no such user", "no such recipient",
    "no such person", "recipient unknown", "unknown recipient", "address unknown",
    "mailbox not found", "mailbox does not exist", "no mailbox", "invalid mailbox",
    "not a valid mailbox", "user not found", "recipient not found",
    "recipientnotfound", "account does not exist", "does not exist",
    "doesn't exist", "unrouteable address", "unroutable address",
    "user doesn't have", "no longer available", "invalid recipient",
    # Other languages; only "user/recipient does not exist" wording, never a bare
    # "unknown", which also covers "sender unknown" (about us, not the mailbox).
    "benutzer unbekannt", "empfänger unbekannt", "empfaenger unbekannt",  # de
    "utilisateur inconnu", "destinataire inconnu",  # fr
    "usuario no existe", "usuario desconocido", "destinatario desconocido",  # es
    "usuário inexistente", "usuario inexistente", "destinatário desconhecido",  # pt
    "utente sconosciuto", "utente inesistente", "destinatario inesistente",  # it
    "onbekende gebruiker", "gebruiker bestaat niet",  # nl
    "нет такого пользователя", "пользователь не найден", "пользователь не существует",  # ru
)

# Providers whose own wording overrides a 5.7.x code: Yandex (incl. Yandex 360
# business domains) answers "550 5.7.1 No such user!" for a missing mailbox.
HOST_MAILBOX_UNKNOWN_PHRASES = {
    "yandex.net": ("no such user",),
    "yandex.ru": ("no such user",),
}

MAILBOX_FULL_HINTS = ("mailbox full", "mailbox is full", "over quota", "quota exceeded", "insufficient storage")
MAILBOX_DISABLED_HINTS = ("account disabled", "account is disabled", "mailbox disabled", "account has been disabled", "inactive account", "account is inactive")

# Not part of a longer dotted number (an IP like 5.1.10.200 is not a status code)
_ENHANCED_RE = re.compile(r"(?<![\d.])([245])\.(\d{1,3})\.(\d{1,3})(?![\d.]*\d)")


@lru_cache
def is_major_mailbox_provider(domain: str | None) -> bool:
    if not domain:
        return False
    return domain.strip().lower().rstrip(".") in MAJOR_MAILBOX_PROVIDERS


def is_accept_all_provider(domain: str | None, mx_hosts: list[dict] | None = None) -> bool:
    d = (domain or "").strip().lower().rstrip(".")
    if d in ACCEPT_ALL_PROVIDERS:
        return True
    for mx in mx_hosts or []:
        if mx_provider_key(str(mx.get("host") or "")) in ACCEPT_ALL_MX_PROVIDERS:
            return True
    return False


def _has(text: str, hints: tuple[str, ...]) -> bool:
    return any(h in text for h in hints)


def classify_smtp_reject_text(message: str | None) -> str:
    """Classify a 5xx reply body.

    Returns one of: ``mailbox_unknown``, ``mailbox_full``, ``mailbox_disabled``,
    ``policy`` or ``ambiguous``.
    """
    text = (message or "").lower()
    strong_policy = _has(text, STRONG_POLICY_HINTS)
    m = _ENHANCED_RE.search(text)
    subject, detail = (int(m.group(2)), int(m.group(3))) if m else (None, None)

    # 1) Enhanced status codes (RFC 3463)
    if subject == 7:
        return "policy"  # 5.7.x security / policy
    if subject == 2 and detail == 2:
        return "mailbox_full"
    if subject == 2 and detail == 1:
        return "policy" if strong_policy else "mailbox_disabled"
    if subject == 1 and detail in {1, 2, 6, 10}:
        # bad mailbox / bad system / moved / M365 RecipientNotFound
        return "policy" if strong_policy else "mailbox_unknown"

    # 2) Microsoft 365 Directory-Based Edge Blocking: the canonical
    #    "recipient does not exist" answer from Exchange Online.
    if subject == 4 and detail == 1 and "recipient address rejected" in text and "access denied" in text:
        return "mailbox_unknown"

    # 3) Phrases
    if strong_policy:
        return "policy"
    if _has(text, MAILBOX_FULL_HINTS):
        return "mailbox_full"
    if _has(text, MAILBOX_DISABLED_HINTS):
        return "mailbox_disabled"
    if _has(text, MAILBOX_UNKNOWN_HINTS):
        return "mailbox_unknown"
    if _has(text, POLICY_REJECT_HINTS):
        return "policy"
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
