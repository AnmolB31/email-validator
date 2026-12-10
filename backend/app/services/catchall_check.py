from collections import OrderedDict
import time
from dataclasses import dataclass
from threading import Lock

from app.config import get_settings
from app.services.provider_policy import is_major_mailbox_provider
from app.services.smtp_check import generate_unlikely_local_part, probe_mailbox, skip_probe_for

_CATCH_ALL_CACHE_TTL_SECONDS = 300
_CATCH_ALL_CACHE_MAX_ENTRIES = 4096
_catch_all_cache: OrderedDict[
    tuple[str, tuple[tuple[str, int], ...]], tuple[float, "CatchAllResult"]
] = OrderedDict()
_catch_all_cache_lock = Lock()


@dataclass(frozen=True)
class CatchAllResult:
    value: bool | None  # True / False / None (unknown)
    reason: str | None


def check_catch_all(domain: str, mx_hosts: list[dict], smtp_status: str) -> CatchAllResult:
    # Only attempt when SMTP probing produced a meaningful accepted/rejected signal
    # (or when we at least connected successfully enough to get those codes).
    if smtp_status in {"blocked", "timeout", "skipped"}:
        return CatchAllResult(
            value=None,
            reason="Catch-all check skipped because SMTP probing was not possible",
        )

    if smtp_status == "unknown":
        return CatchAllResult(
            value=None,
            reason="Catch-all check skipped because SMTP probing was inconclusive",
        )

    return probe_domain_catch_all(domain, mx_hosts)


def probe_domain_catch_all(domain: str, mx_hosts: list[dict]) -> CatchAllResult:
    settings = get_settings()
    if not settings.smtp_check_enabled:
        return CatchAllResult(
            value=None,
            reason="Catch-all check skipped because SMTP checks are disabled",
        )

    if skip_probe_for(domain, mx_hosts):
        return CatchAllResult(
            value=None,
            reason="Catch-all check skipped for major mailbox providers (SMTP probing unreliable)",
        )

    if not mx_hosts:
        return CatchAllResult(value=None, reason="No MX hosts available for catch-all probe")

    cache_key = (
        domain.strip().lower().rstrip("."),
        tuple(
            (str(mx.get("host") or "").lower(), int(mx.get("preference") or 0))
            for mx in mx_hosts
        ),
    )
    now = time.monotonic()
    with _catch_all_cache_lock:
        cached = _catch_all_cache.get(cache_key)
        if cached:
            expires_at, result = cached
            if expires_at > now:
                _catch_all_cache.move_to_end(cache_key)
                return result
            del _catch_all_cache[cache_key]

    result = _probe_catch_all(domain, mx_hosts)
    if result.value is not None:
        with _catch_all_cache_lock:
            _catch_all_cache[cache_key] = (
                time.monotonic() + _CATCH_ALL_CACHE_TTL_SECONDS,
                result,
            )
            _catch_all_cache.move_to_end(cache_key)
            while len(_catch_all_cache) > _CATCH_ALL_CACHE_MAX_ENTRIES:
                _catch_all_cache.popitem(last=False)
    return result


def clear_catch_all_cache() -> None:
    with _catch_all_cache_lock:
        _catch_all_cache.clear()


def _probe_catch_all(domain: str, mx_hosts: list[dict]) -> CatchAllResult:
    result = probe_mailbox(f"{generate_unlikely_local_part(domain)}@{domain}", mx_hosts)

    if result.status == "accepted":
        # Accepting one made-up mailbox may be a glitch: it takes two
        again = probe_mailbox(f"{generate_unlikely_local_part(domain, 1)}@{domain}", mx_hosts)
        if again.status == "rejected":
            return CatchAllResult(
                value=None,
                reason="Catch-all probe inconclusive: one made-up recipient accepted, another rejected",
            )
        return CatchAllResult(
            value=True,
            reason="Domain accepted a deliberately unlikely recipient (possible catch-all)",
        )
    if result.status == "rejected":
        return CatchAllResult(
            value=False,
            reason="Domain rejected an unlikely recipient (not behaving as catch-all)",
        )
    return CatchAllResult(
        value=None,
        reason=f"Catch-all probe inconclusive: {result.reason or result.status}",
    )
