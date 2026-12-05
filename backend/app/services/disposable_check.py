from functools import lru_cache

from app.config import DATA_DIR


@lru_cache
def _load_disposable_domains() -> frozenset[str]:
    path = DATA_DIR / "disposable_domains.txt"
    if not path.exists():
        return frozenset()
    domains: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        cleaned = line.strip().lower()
        if cleaned and not cleaned.startswith("#"):
            domains.add(cleaned)
    return frozenset(domains)


def is_disposable_domain(domain: str | None) -> bool:
    if not domain:
        return False
    domain = domain.strip().lower().rstrip(".")
    disposable = _load_disposable_domains()
    if domain in disposable:
        return True
    # Check parent domains for subdomain disposable hosts
    parts = domain.split(".")
    for i in range(1, len(parts) - 1):
        candidate = ".".join(parts[i:])
        if candidate in disposable:
            return True
    return False


def reload_disposable_domains() -> None:
    _load_disposable_domains.cache_clear()


# Shared mail infrastructure that must never be treated as disposable, even if
# a future list update adds it by mistake (it hosts millions of real domains).
_LEGIT_MX_PROVIDERS = frozenset(
    {
        "google.com", "googlemail.com", "outlook.com", "hotmail.com", "office365.us",
        "zoho.com", "zoho.in", "zoho.eu", "yandex.net", "yandex.ru", "mail.ru",
        "secureserver.net", "mimecast.com", "pphosted.com", "messagelabs.com",
        "amazonaws.com", "sendgrid.net", "mailgun.org", "emailsrvr.com", "ovh.net",
        "titan.email", "hostinger.com", "gandi.net", "privateemail.com",
        "registrar-servers.com", "migadu.com", "improvmx.com", "forwardemail.net",
        "icloud.com", "messagingengine.com", "protonmail.ch", "gmx.net", "web.de",
        "yahoodns.net", "qq.com", "163.com", "mxrouting.net", "barracudanetworks.com",
    }
)


def disposable_mx_provider(mx_hosts: list[dict] | None) -> str | None:
    """Registrable domain of an MX host that belongs to a disposable service.

    Catches brand-new throwaway domains that are not on the list yet but are
    served by the same mail servers as known disposable services.
    """
    from app.services.provider_policy import mx_provider_key

    disposable = _load_disposable_domains()
    for mx in mx_hosts or []:
        host = str(mx.get("host") or "").strip().lower().rstrip(".")
        if not host:
            continue
        key = mx_provider_key(host)
        if key in _LEGIT_MX_PROVIDERS:
            continue
        if key in disposable or host in disposable:
            return key
    return None
