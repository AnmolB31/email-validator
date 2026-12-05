"""Signed job-completion webhooks with SSRF protection."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import logging
import socket
import threading
import time
from urllib.parse import urlparse

import httpx

from app.config import get_settings

logger = logging.getLogger("vali-mail.webhooks")


class CallbackUrlError(ValueError):
    pass


def _signing_secret() -> bytes:
    s = get_settings()
    return (s.webhook_signing_secret or s.jwt_secret).encode("utf-8")


def sign(body: bytes) -> str:
    return "sha256=" + hmac.new(_signing_secret(), body, hashlib.sha256).hexdigest()


def _is_public_ip(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip.split("%", 1)[0])  # drop IPv6 zone id
    except ValueError:
        return False
    # ::ffff:127.0.0.1, 64:ff9b::7f00:1 etc. wrap an IPv4 address: judge that one
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.ipv4_mapped is not None:
            addr = addr.ipv4_mapped
        elif addr in ipaddress.ip_network("64:ff9b::/96"):
            addr = ipaddress.IPv4Address(int(addr) & 0xFFFFFFFF)
    return addr.is_global and not (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def _resolve_public(hostname: str, port: int) -> str:
    """Resolve once; every address must be public. Returns the IP to connect to."""
    try:
        infos = socket.getaddrinfo(hostname, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise CallbackUrlError("Callback host does not resolve") from exc
    ips = [info[4][0] for info in infos]
    if not ips or not all(_is_public_ip(ip) for ip in ips):
        raise CallbackUrlError("Callback URL must point to a public address")
    # Prefer IPv4: many servers have broken IPv6 routes
    ips.sort(key=lambda ip: ":" in ip)
    return ips[0]


def validate_callback_url(url: str, *, resolve: bool = True) -> str:
    """Only public http(s) endpoints. HTTPS required in production."""
    url = (url or "").strip()
    if not url:
        raise CallbackUrlError("Callback URL is empty")
    if len(url) > 500:
        raise CallbackUrlError("Callback URL is too long (max 500 characters)")
    parsed = urlparse(url)
    allowed = {"https"} if get_settings().is_production else {"https", "http"}
    if parsed.scheme not in allowed:
        raise CallbackUrlError("Callback URL must use https")
    if not parsed.hostname or parsed.username or parsed.password:
        raise CallbackUrlError("Callback URL must be a plain https://host/path URL")
    try:
        parsed.port
    except ValueError as exc:
        raise CallbackUrlError("Callback URL has an invalid port") from exc
    if resolve:
        _resolve_public(parsed.hostname, parsed.port or _default_port(parsed.scheme))
    return url


def _default_port(scheme: str) -> int:
    return 443 if scheme == "https" else 80


def build_pinned_request(url: str, body: bytes, headers: dict[str, str]) -> httpx.Request:
    """A POST that connects to an IP checked *now*, not to whatever the name
    resolves to later.

    Checking the URL and then letting the HTTP client resolve the name again
    leaves a DNS-rebinding window: a hostile DNS server can answer with a
    public IP for the check and 127.0.0.1 / 169.254.169.254 for the request.
    Here the name is resolved exactly once; the connection goes to that IP,
    while the Host header, TLS SNI and certificate check still use the real
    hostname (so HTTPS stays fully verified).
    """
    validate_callback_url(url, resolve=False)
    parsed = urlparse(url)
    hostname = parsed.hostname or ""
    port = parsed.port or _default_port(parsed.scheme)
    ip = _resolve_public(hostname, port)
    pinned = httpx.URL(url).copy_with(host=ip)
    host_header = hostname if parsed.port is None else f"{hostname}:{parsed.port}"
    extensions = {"sni_hostname": hostname} if parsed.scheme == "https" else {}
    return httpx.Request(
        "POST",
        pinned,
        content=body,
        headers={**headers, "Host": host_header},
        extensions=extensions,
    )


def deliver_webhook(url: str, payload: dict, *, client: httpx.Client | None = None) -> bool:
    """POST with 3 retries (1s, 5s, 25s back-off). Returns True on a 2xx."""
    body = json.dumps(payload, default=str).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Vali-Mail-Webhook/1.0",
        "X-ValiMail-Event": str(payload.get("event", "bulk.completed")),
        "X-ValiMail-Signature": sign(body),
    }
    own_client = client is None
    if client is None:
        client = httpx.Client(
            timeout=get_settings().webhook_timeout_seconds, follow_redirects=False
        )
    try:
        for attempt, delay in enumerate((0, 1, 5, 25)):
            if delay:
                time.sleep(delay)
            try:
                # Re-resolved and re-checked on every attempt (DNS may change)
                request = build_pinned_request(url, body, headers)
                res = client.send(request)
                if 200 <= res.status_code < 300:
                    return True
                logger.warning(
                    "Webhook %s returned %s (attempt %s)", url, res.status_code, attempt + 1
                )
            except CallbackUrlError as exc:
                logger.warning("Webhook %s rejected: %s", url, exc)
                return False
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Webhook %s failed (attempt %s): %s", url, attempt + 1, type(exc).__name__
                )
        return False
    finally:
        if own_client:
            client.close()


def send_job_webhook(url: str, payload: dict) -> None:
    """Fire-and-forget delivery in a background thread."""
    threading.Thread(
        target=deliver_webhook, args=(url, payload), name="job-webhook", daemon=True
    ).start()
