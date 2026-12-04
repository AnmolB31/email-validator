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
    addr = ipaddress.ip_address(ip)
    return not (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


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
    if resolve:
        try:
            infos = socket.getaddrinfo(parsed.hostname, parsed.port or 443, proto=socket.IPPROTO_TCP)
        except socket.gaierror as exc:
            raise CallbackUrlError("Callback host does not resolve") from exc
        if not infos or not all(_is_public_ip(info[4][0]) for info in infos):
            raise CallbackUrlError("Callback URL must point to a public address")
    return url


def send_job_webhook(url: str, payload: dict) -> None:
    """Fire-and-forget POST with 3 attempts (1s, 5s, 25s back-off)."""

    def worker() -> None:
        body = json.dumps(payload, default=str).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "Vali-Mail-Webhook/1.0",
            "X-ValiMail-Event": str(payload.get("event", "bulk.completed")),
            "X-ValiMail-Signature": sign(body),
        }
        for attempt, delay in enumerate((0, 1, 5, 25)):
            if delay:
                time.sleep(delay)
            try:
                # Re-check at send time (DNS may have changed since upload)
                validate_callback_url(url)
                with httpx.Client(
                    timeout=get_settings().webhook_timeout_seconds, follow_redirects=False
                ) as client:
                    res = client.post(url, content=body, headers=headers)
                if 200 <= res.status_code < 300:
                    return
                logger.warning("Webhook %s returned %s (attempt %s)", url, res.status_code, attempt + 1)
            except CallbackUrlError as exc:
                logger.warning("Webhook %s rejected: %s", url, exc)
                return
            except Exception as exc:  # noqa: BLE001
                logger.warning("Webhook %s failed (attempt %s): %s", url, attempt + 1, type(exc).__name__)

    threading.Thread(target=worker, name="job-webhook", daemon=True).start()
