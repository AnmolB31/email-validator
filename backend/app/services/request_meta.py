"""Client IP / user agent of a request, for sessions and account history."""

from __future__ import annotations

from fastapi import Request

from app.config import get_settings


def client_meta(request: Request | None) -> tuple[str | None, str | None]:
    if request is None:
        return None, None
    # Forwarding headers are client-controlled unless a trusted proxy sets them.
    # Same rule as the rate limiter: only read them with TRUST_PROXY_HEADERS=true,
    # and then use the right-most hop (the address our own proxy saw).
    ip: str | None = None
    if get_settings().trust_proxy_headers:
        real_ip = (request.headers.get("x-real-ip") or "").strip()
        forwarded = request.headers.get("x-forwarded-for") or ""
        ip = real_ip or (forwarded.split(",")[-1].strip() if forwarded else None)
    if not ip and request.client:
        ip = request.client.host
    ua = (request.headers.get("user-agent") or "")[:255] or None
    return (ip[:64] if ip else None), ua
