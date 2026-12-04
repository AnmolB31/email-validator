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
