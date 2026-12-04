from dataclasses import dataclass
from functools import lru_cache

from app.config import DATA_DIR


@dataclass
class RoleResult:
    is_role_based: bool
    prefix: str | None


@lru_cache
def _load_role_prefixes() -> frozenset[str]:
    path = DATA_DIR / "role_prefixes.txt"
    if not path.exists():
        return frozenset()
    prefixes: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        cleaned = line.strip().lower()
        if cleaned and not cleaned.startswith("#"):
            prefixes.add(cleaned)
    return frozenset(prefixes)


def check_role_based(local_part: str | None) -> RoleResult:
    if not local_part:
        return RoleResult(is_role_based=False, prefix=None)

    local = local_part.strip().lower()
    # Strip plus-tag for role matching (e.g. support+tag)
    base = local.split("+", 1)[0]
    prefixes = _load_role_prefixes()

    if base in prefixes:
        return RoleResult(is_role_based=True, prefix=base)

    # Also match exact local part with separators normalized
    normalized = base.replace(".", "").replace("_", "").replace("-", "")
    for prefix in prefixes:
        candidate = prefix.replace(".", "").replace("_", "").replace("-", "")
        if normalized == candidate:
            return RoleResult(is_role_based=True, prefix=prefix)

    return RoleResult(is_role_based=False, prefix=None)


def reload_role_prefixes() -> None:
    _load_role_prefixes.cache_clear()


# Local parts that should never be mailed even when the mailbox exists.
_DO_NOT_MAIL = frozenset(
    {
        "noreply", "no-reply", "no_reply", "donotreply", "do-not-reply", "do_not_reply",
        "mailer-daemon", "mailerdaemon", "bounce", "bounces", "unsubscribe",
    }
)
# Addresses commonly used as spam traps / complaint inboxes.
_POSSIBLE_TRAP = frozenset(
    {"abuse", "spam", "spamtrap", "spam-trap", "honeypot", "trap", "blackhole", "devnull"}
)


def toxic_kind(local_part: str | None) -> str | None:
    """'do_not_mail' | 'possible_trap' | None (heuristic, by local part)."""
    if not local_part:
        return None
    base = local_part.strip().lower().split("+", 1)[0]
    if base in _POSSIBLE_TRAP:
        return "possible_trap"
    if base in _DO_NOT_MAIL:
        return "do_not_mail"
    return None
