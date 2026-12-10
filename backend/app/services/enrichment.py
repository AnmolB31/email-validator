"""Commercial-style enrichment fields for verification results.

Implements locally what products like ZeroBounce/Kickbox expose in their
response payloads — without paid APIs.
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

from app.config import DATA_DIR, get_settings

COMMON_DOMAIN_TYPOS: dict[str, str] = {
    "gmial.com": "gmail.com",
    "gmal.com": "gmail.com",
    "gamil.com": "gmail.com",
    "gnail.com": "gmail.com",
    "gmai.com": "gmail.com",
    "gmail.co": "gmail.com",
    "gmail.cm": "gmail.com",
    "hotmial.com": "hotmail.com",
    "hotmal.com": "hotmail.com",
    "hotnail.com": "hotmail.com",
    "outlok.com": "outlook.com",
    "outllok.com": "outlook.com",
    "yaho.com": "yahoo.com",
    "yahooo.com": "yahoo.com",
    "yhoo.com": "yahoo.com",
    "yhaoo.com": "yahoo.com",
    "yaoho.com": "yahoo.com",
    "hotamil.com": "hotmail.com",
    "oultook.com": "outlook.com",
    "otulook.com": "outlook.com",
    "icoud.com": "icloud.com",
    "icliud.com": "icloud.com",
    "iclod.com": "icloud.com",
    "icloud.co": "icloud.com",
    # Seen on real sign-up forms, and too far from the provider to spot by rule
    "aagmail.com": "gmail.com",
    "ccgmail.com": "gmail.com",
    "gaamil.com": "gmail.com",
    "gailm.com": "gmail.com",
    "gamial.com": "gmail.com",
    "ggmal.com": "gmail.com",
    "gmail.cn": "gmail.com",
    "gmeial.com": "gmail.com",
    "gmiel.com": "gmail.com",
    "gmila.com": "gmail.com",
    "gmili.com": "gmail.com",
    "mygmail.com": "gmail.com",
    "hhotmal.com": "hotmail.com",
    "hoatmil.com": "hotmail.com",
    "homtial.com": "hotmail.com",
    "hotmaai.com": "hotmail.com",
    "hotmauk.com": "hotmail.com",
    "hotnaik.com": "hotmail.com",
    "hotrnail.com": "hotmail.com",
    "htmial.com": "hotmail.com",
    "htoamil.com": "hotmail.com",
    "aoulook.com": "outlook.com",
    "outlk.com": "outlook.com",
    "uahho.com": "yahoo.com",
    "uaho.com": "yahoo.com",
    "iclode.com": "icloud.com",
    "ccomast.net": "comcast.net",
    "comasst.net": "comcast.net",
    "comcacast.net": "comcast.net",
    "comcsdt.net": "comcast.net",
    "earlink.net": "earthlink.net",
    "rthlink.net": "earthlink.net",
}

# A domain that really receives mail counts as a typo only next to one of these. Near
# shorter names there are too many real companies (ge.com / me.com, ey.com / hey.com).
TYPO_TARGETS = (
    "gmail.com", "hotmail.com", "outlook.com", "yahoo.com", "icloud.com", "ymail.com",
    "googlemail.com", "protonmail.com", "rediffmail.com", "rocketmail.com", "fastmail.com",
    "comcast.net", "verizon.net", "sbcglobal.net", "bellsouth.net", "earthlink.net",
)
# One letter away from a target, but real mail domains
REAL_LOOKALIKES = frozenset(
    {
        "cmail.com", "email.com", "fmail.com", "grail.com", "hostmail.com", "jmail.com",
        "mail.com", "pmail.com", "qmail.com", "ymail.com",
        "cloud.com", "hicloud.com", "jcloud.com", "lcloud.com", "ncloud.com", "pcloud.com",
        "qcloud.com", "ycloud.com",
    }
)

PROVIDER_HINTS: list[tuple[str, str]] = [
    ("google", "google"),
    ("gmail", "google"),
    ("googlemail", "google"),
    ("protection.outlook.com", "microsoft"),
    ("mail.protection.outlook", "microsoft"),
    ("outlook.com", "microsoft"),
    ("hotmail", "microsoft"),
    ("yahoodns", "yahoo"),
    ("yahoo.com", "yahoo"),
    ("protonmail", "protonmail"),
    ("pp.tempurl", "protonmail"),
    ("zoho", "zoho"),
    ("pphosted", "proofpoint"),
    ("messagelabs", "symantec"),
    ("mimecast", "mimecast"),
    ("mailgun", "mailgun"),
    ("sendgrid", "sendgrid"),
    ("amazonaws", "amazon_ses"),
    ("secureserver", "godaddy"),
    ("emailsrvr", "rackspace"),
    ("mx.aol", "aol"),
    ("icloud", "apple"),
    ("mail.me.com", "apple"),
]


@lru_cache
def _load_free_domains() -> frozenset[str]:
    path = DATA_DIR / "free_email_domains.txt"
    if not path.exists():
        return frozenset(COMMON_DOMAIN_TYPOS.values())
    domains = {
        line.strip().lower()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    }
    return frozenset(domains)


def is_free_email_domain(domain: str | None) -> bool:
    if not domain:
        return False
    return domain.strip().lower().rstrip(".") in _load_free_domains()


def suggest_did_you_mean(
    local_part: str | None, domain: str | None, receives_mail: bool = False
) -> str | None:
    if not domain or not local_part:
        return None
    suggested = suggest_domain(domain, receives_mail)
    return f"{local_part}@{suggested}" if suggested else None


@lru_cache(maxsize=65536)
def suggest_domain(domain: str, receives_mail: bool = False) -> str | None:
    """Typo suggestion for a domain. Cached per domain: bulk lists repeat
    domains thousands of times and edit distance is pure-Python CPU work.

    ``receives_mail``: the domain works, so it may be a real company. Only a
    near-certain typo of a big provider counts then."""
    domain = domain.lower().rstrip(".")
    if domain in COMMON_DOMAIN_TYPOS:
        return COMMON_DOMAIN_TYPOS[domain]
    if domain in _load_free_domains() or domain in TYPO_TARGETS:
        return None
    from app.services.disposable_check import is_disposable_domain

    if is_disposable_domain(domain):
        return None  # e.g. yopmail.com is not a typo of ymail.com

    if receives_mail:
        as_com = re.sub(r"\.(co|cm)$", ".com", domain)
        if as_com in REAL_LOOKALIKES:
            return None
        for target in TYPO_TARGETS:
            if _squeezed(as_com) == _squeezed(target) or (
                abs(len(as_com) - len(target)) <= 1 and _edit_distance(as_com, target) <= 1
            ):
                return target
        return None

    best: tuple[int, str] | None = None
    # The most-mistyped providers first, so a tie always gives the same suggestion
    for candidate in TYPO_TARGETS + tuple(sorted(_load_free_domains())):
        if abs(len(candidate) - len(domain)) > 2:
            continue
        dist = _edit_distance(domain, candidate)
        if 0 < dist <= 2:
            if best is None or dist < best[0]:
                best = (dist, candidate)
    return best[1] if best else None


def _squeezed(domain: str) -> str:
    """Without digits and repeated letters: 00hotmaill.com -> hotmail.com"""
    return re.sub(r"(.)\1+", r"\1", re.sub(r"\d", "", domain))


def _edit_distance(a: str, b: str) -> int:
    """Keystrokes between two words; two swapped letters (gmali / gmail) count as one."""
    before: list[int] = []
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        curr = [i]
        for j, cb in enumerate(b, 1):
            ins = curr[j - 1] + 1
            delete = prev[j] + 1
            sub = prev[j - 1] + (ca != cb)
            best = min(ins, delete, sub)
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                best = min(best, before[j - 2] + 1)
            curr.append(best)
        before, prev = prev, curr
    return prev[-1]


def parse_name_from_local(local_part: str | None) -> tuple[str | None, str | None]:
    if not local_part:
        return None, None
    base = local_part.split("+", 1)[0]
    # Strip digits-only trailing tags like john.doe123
    base = re.sub(r"\d+$", "", base)
    for sep in (".", "_", "-"):
        if sep in base:
            parts = [p for p in base.split(sep) if p]
            if len(parts) >= 2 and all(re.fullmatch(r"[A-Za-z]{2,}", p) for p in parts[:2]):
                return parts[0].capitalize(), parts[1].capitalize()
    return None, None


def detect_smtp_provider(mx_hosts: list[dict]) -> str | None:
    if not mx_hosts:
        return None
    host = (mx_hosts[0].get("host") or "").lower()
    for needle, provider in PROVIDER_HINTS:
        if needle in host:
            return provider
    return None


_AGE_CACHE_OK_SECONDS = 7 * 24 * 3600  # registration dates do not change
_AGE_CACHE_MISS_SECONDS = 3600  # retry failed lookups after an hour
_AGE_CACHE_MAX = 50_000
_age_cache: "OrderedDict[str, tuple[float, int | None]]" = OrderedDict()
_age_cache_lock = threading.Lock()


def clear_domain_age_cache() -> None:
    with _age_cache_lock:
        _age_cache.clear()


def lookup_domain_age_days(domain: str | None) -> int | None:
    """Registration age from RDAP (registry data). Returns None when unknown.

    Cached per registrable domain, skipped for free-mail providers (their age
    says nothing about the address), and bounded to one short HTTP request so
    a slow registry never stalls a verification.
    """
    if not domain:
        return None
    from app.services.provider_policy import mx_provider_key

    registrable = mx_provider_key(domain.strip().lower().rstrip("."))
    if not registrable or "." not in registrable or is_free_email_domain(registrable):
        return None

    now = time.monotonic()
    with _age_cache_lock:
        hit = _age_cache.get(registrable)
        if hit and hit[0] > now:
            _age_cache.move_to_end(registrable)
            created_ordinal = hit[1]
            if created_ordinal is None:
                return None
            return max(0, datetime.now(timezone.utc).toordinal() - created_ordinal)

    age = _fetch_rdap_age(registrable)
    created = None if age is None else datetime.now(timezone.utc).toordinal() - age
    ttl = _AGE_CACHE_OK_SECONDS if age is not None else _AGE_CACHE_MISS_SECONDS
    with _age_cache_lock:
        _age_cache[registrable] = (time.monotonic() + ttl, created)
        _age_cache.move_to_end(registrable)
        while len(_age_cache) > _AGE_CACHE_MAX:
            _age_cache.popitem(last=False)
    return age


def _fetch_rdap_age(domain: str) -> int | None:
    timeout = max(2, min(get_settings().dns_timeout_seconds + 1, 4))
    # rdap.org redirects to the authoritative registry for any TLD
    req = urllib.request.Request(
        f"https://rdap.org/domain/{domain}",
        headers={"Accept": "application/rdap+json, application/json", "User-Agent": "Vali-Mail/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read(512_000).decode("utf-8", errors="ignore"))
    except Exception:  # noqa: BLE001 - network/HTTP/JSON errors → unknown
        return None
    return _age_from_rdap(data)


def _age_from_rdap(data: dict[str, Any]) -> int | None:
    events = data.get("events") or []
    registration = None
    for event in events:
        action = (event.get("eventAction") or "").lower()
        if action in {"registration", "registered"}:
            registration = event.get("eventDate")
            break
    if not registration and events:
        # Some registries only expose last changed; skip rather than lie
        return None
    if not registration:
        return None
    try:
        # RDAP dates are usually ISO-8601
        cleaned = registration.replace("Z", "+00:00")
        created = datetime.fromisoformat(cleaned)
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        delta = datetime.now(timezone.utc) - created.astimezone(timezone.utc)
        return max(0, delta.days)
    except Exception:  # noqa: BLE001
        return None


def derive_sub_status(
    *,
    syntax_ok: bool,
    domain_ok: bool,
    mx_ok: bool,
    disposable: bool,
    role_based: bool,
    smtp_status: str,
    smtp_confident: bool,
    catch_all: bool | None,
    did_you_mean: str | None,
    dns_ambiguous: bool,
) -> str | None:
    if not syntax_ok:
        return "failed_syntax_check"
    if did_you_mean:
        return "possible_typo"
    if not domain_ok and not dns_ambiguous:
        return "no_dns_entries"
    if not mx_ok and not dns_ambiguous:
        return "does_not_accept_mail"
    if disposable:
        return "disposable"
    if role_based and catch_all is True:
        return "role_based_catch_all"
    if role_based:
        return "role_based"
    if catch_all is True:
        return "accept_all"
    if smtp_status == "rejected" and smtp_confident:
        return "mailbox_not_found"
    if smtp_status == "accepted" and catch_all is False:
        return "mailbox_accepted"
    if smtp_status == "accepted":
        return "mailbox_acceptance_unconfirmed"
    if smtp_status == "timeout":
        return "timeout_exceeded"
    if smtp_status == "blocked":
        return "failed_smtp_connection"
    if smtp_status == "unknown":
        return "mail_server_did_not_respond"
    if dns_ambiguous:
        return "mail_server_temporary_error"
    return None


def build_enrichment(
    *,
    local_part: str | None,
    domain: str | None,
    mx_hosts: list[dict],
    syntax_ok: bool,
    domain_ok: bool,
    mx_ok: bool,
    disposable: bool,
    role_based: bool,
    smtp_status: str,
    smtp_confident: bool,
    catch_all: bool | None,
    dns_ambiguous: bool,
    include_domain_age: bool = True,
) -> dict[str, Any]:
    free_email = is_free_email_domain(domain)
    receives_mail = (domain_ok and mx_ok) or dns_ambiguous  # or at least it might
    did_you_mean = suggest_did_you_mean(local_part, domain, receives_mail) if syntax_ok else None

    firstname, lastname = parse_name_from_local(local_part)
    mx_record = mx_hosts[0]["host"] if mx_hosts else None
    smtp_provider = detect_smtp_provider(mx_hosts)
    domain_age_days = lookup_domain_age_days(domain) if include_domain_age and domain_ok else None
    sub_status = derive_sub_status(
        syntax_ok=syntax_ok,
        domain_ok=domain_ok,
        mx_ok=mx_ok,
        disposable=disposable,
        role_based=role_based,
        smtp_status=smtp_status,
        smtp_confident=smtp_confident,
        catch_all=catch_all,
        did_you_mean=did_you_mean,
        dns_ambiguous=dns_ambiguous,
    )

    return {
        "sub_status": sub_status,
        "free_email": free_email,
        "did_you_mean": did_you_mean,
        "account": local_part,
        "domain": domain,
        "domain_age_days": domain_age_days,
        "smtp_provider": smtp_provider,
        "mx_found": bool(mx_ok and mx_hosts),
        "mx_record": mx_record,
        "firstname": firstname,
        "lastname": lastname,
    }
