"""Cloudflare Turnstile CAPTCHA: stops bots from signing up for free credits and
from sending password-reset emails in bulk. Off unless both keys are set."""

from __future__ import annotations

import logging

import httpx
from fastapi import HTTPException, status

from app.config import get_settings

logger = logging.getLogger(__name__)

VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def captcha_site_key() -> str | None:
    """The public key the browser needs, or None when the CAPTCHA is off."""
    s = get_settings()
    site, secret = s.turnstile_site_key.strip(), s.turnstile_secret_key.strip()
    return site if site and secret else None


def verify_captcha(token: str | None, ip: str | None) -> None:
    """Raise 400 unless Cloudflare confirms the token. No-op when the CAPTCHA is off."""
    if not captcha_site_key():
        return
    if not token:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Please complete the security check.")
    data = {"secret": get_settings().turnstile_secret_key.strip(), "response": token}
    if ip:
        data["remoteip"] = ip
    try:
        res = httpx.post(VERIFY_URL, data=data, timeout=10)
        res.raise_for_status()
        result = res.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Turnstile verification unavailable: %s", exc)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "The security check is unavailable. Please try again in a minute."
        ) from exc
    if not result.get("success"):
        logger.info("Turnstile rejected a token: %s", result.get("error-codes"))
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The security check failed. Please try it again.")
