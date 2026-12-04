"""Production-oriented request middleware for Vali-Mail."""

from __future__ import annotations

import math
import time
import uuid
from collections import defaultdict, deque
from threading import Lock

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.config import get_settings


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        request.state.request_id = request_id
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - started) * 1000
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time-ms"] = f"{elapsed_ms:.1f}"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Simple in-memory rate limiter suitable for single-node local/prod POC."""

    def __init__(self, app, *, limit: int = 120, window: int = 60, trust_proxy: bool = False):
        super().__init__(app)
        self.limit = limit
        self.window = window
        self.trust_proxy = trust_proxy
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()
        self._last_prune = time.time()

    def _client_key(self, request: Request) -> str:
        # X-Forwarded-For is client-controlled unless a trusted proxy sets it.
        # Only read it when TRUST_PROXY_HEADERS=true (app behind Caddy/Nginx);
        # then use the right-most hop, i.e. the address our proxy actually saw.
        if self.trust_proxy:
            real_ip = request.headers.get("x-real-ip")
            if real_ip:
                return real_ip.strip()
            forwarded = request.headers.get("x-forwarded-for")
            if forwarded:
                return forwarded.split(",")[-1].strip()
        if request.client and request.client.host:
            return request.client.host
        return "unknown"

    def _prune(self, now: float) -> None:
        """Drop idle clients so the table does not grow forever."""
        if now - self._last_prune < self.window:
            return
        self._last_prune = now
        for key in [k for k, b in self._hits.items() if not b or now - b[-1] >= self.window]:
            del self._hits[key]

    async def dispatch(self, request: Request, call_next) -> Response:
        # Never rate-limit health / docs / CORS preflight
        if request.method == "OPTIONS":
            return await call_next(request)
        if request.url.path in {"/health", "/", "/docs", "/openapi.json", "/redoc"}:
            return await call_next(request)

        settings = get_settings()
        limit = getattr(settings, "rate_limit_per_minute", self.limit)
        now = time.time()
        key = self._client_key(request)

        with self._lock:
            self._prune(now)
            bucket = self._hits[key]
            # Drop timestamps that are outside the active window (>= avoids boundary drift).
            while bucket and now - bucket[0] >= self.window:
                bucket.popleft()
            if len(bucket) >= limit:
                # Seconds until the oldest hit exits the window; always >= 1 for HTTP Retry-After.
                oldest = bucket[0]
                remaining = oldest + self.window - now
                retry_after = max(1, math.ceil(remaining))
                return JSONResponse(
                    status_code=429,
                    content={
                        "detail": "Rate limit exceeded. Please retry in a minute.",
                        "retry_after_seconds": retry_after,
                    },
                    headers={"Retry-After": str(retry_after)},
                )
            bucket.append(now)

        return await call_next(request)
