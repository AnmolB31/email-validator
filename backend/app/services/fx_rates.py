"""Live USD exchange rates for showing local-currency prices.

Prices are stored and billed in USD only; these rates just convert them for display.
Rates come from ExchangeRate-API's free open endpoint (updated daily, no key) and are
cached in memory, so the provider is called at most a few times a day.
"""

from __future__ import annotations

import logging
import threading
import time

import httpx

logger = logging.getLogger(__name__)

RATES_URL = "https://open.er-api.com/v6/latest/USD"
CACHE_SECONDS = 6 * 3600
RETRY_SECONDS = 15 * 60  # after a failed fetch, keep serving the old rates this long

_lock = threading.Lock()
_cached: dict | None = None
_next_fetch = 0.0


def _fetch() -> dict:
    res = httpx.get(RATES_URL, timeout=10)
    res.raise_for_status()
    data = res.json()
    rates = {
        code: float(rate)
        for code, rate in (data.get("rates") or {}).items()
        if isinstance(rate, (int, float)) and rate > 0
    }
    if data.get("result") != "success" or rates.get("USD") != 1:
        raise ValueError("unexpected response")
    return {"base": "USD", "rates": rates, "updated_at": data.get("time_last_update_utc")}


def get_usd_rates() -> dict | None:
    """Units of each currency per 1 USD, or None if rates were never fetched."""
    global _cached, _next_fetch
    with _lock:
        if time.monotonic() >= _next_fetch:
            try:
                _cached = _fetch()
                _next_fetch = time.monotonic() + CACHE_SECONDS
            except (httpx.HTTPError, ValueError) as exc:
                logger.warning("Fetching exchange rates failed: %s: %s", type(exc).__name__, exc)
                _next_fetch = time.monotonic() + RETRY_SECONDS
        return _cached
