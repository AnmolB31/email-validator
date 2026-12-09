"""Outbound transactional email (verification, password reset, notices).

Two transports: any SMTP relay (MAIL_SMTP_*), or Brevo's HTTPS API
(BREVO_API_KEY) for hosts that block outbound SMTP ports.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
import threading
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr

import httpx

from app.config import get_settings

logger = logging.getLogger("vali-mail.mail")


def _build(
    to: str, subject: str, text: str, html: str | None, headers: dict[str, str] | None = None
) -> EmailMessage:
    settings = get_settings()
    msg = EmailMessage()
    msg["From"] = settings.mail_from
    msg["To"] = to
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=settings.mail_from.rsplit("@", 1)[-1].strip("> "))
    for name, value in (headers or {}).items():
        msg[name] = value
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    return msg


BREVO_URL = "https://api.brevo.com/v3/smtp/email"


def _send_brevo(
    to: str, subject: str, text: str, html: str | None, headers: dict[str, str] | None = None
) -> bool:
    settings = get_settings()
    name, address = parseaddr(settings.mail_from)
    payload = {
        "sender": {"email": address, **({"name": name} if name else {})},
        "to": [{"email": to}],
        "subject": subject,
        "textContent": text,
        **({"htmlContent": html} if html else {}),
        **({"headers": headers} if headers else {}),
    }
    try:
        res = httpx.post(
            BREVO_URL,
            json=payload,
            headers={"api-key": settings.brevo_api_key.strip(), "accept": "application/json"},
            timeout=20,
        )
    except httpx.HTTPError as exc:
        logger.error("Sending email to %s via Brevo failed: %s: %s", to, type(exc).__name__, exc)
        return False
    if res.status_code >= 300:
        logger.error(
            "Sending email to %s via Brevo failed: HTTP %s %s", to, res.status_code, res.text[:300]
        )
        return False
    return True


def send_email_now(
    to: str, subject: str, text: str, html: str | None = None, headers: dict[str, str] | None = None
) -> bool:
    """Send synchronously. Returns False (and logs) on failure; never raises."""
    settings = get_settings()
    if not settings.mail_enabled:
        logger.warning("No mail provider configured; email to %s not sent (%s)", to, subject)
        return False
    if settings.brevo_api_key.strip():
        return _send_brevo(to, subject, text, html, headers)
    msg = _build(to, subject, text, html, headers)
    security = settings.mail_smtp_security.strip().lower()
    context = ssl.create_default_context()
    try:
        if security == "ssl":
            server: smtplib.SMTP = smtplib.SMTP_SSL(
                settings.mail_smtp_host, settings.mail_smtp_port, timeout=20, context=context
            )
        else:
            server = smtplib.SMTP(settings.mail_smtp_host, settings.mail_smtp_port, timeout=20)
        with server:
            server.ehlo()
            if security == "starttls":
                server.starttls(context=context)
                server.ehlo()
            if settings.mail_smtp_username:
                server.login(settings.mail_smtp_username, settings.mail_smtp_password)
            server.send_message(msg)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.error("Sending email to %s failed: %s: %s", to, type(exc).__name__, exc)
        return False


def send_email(
    to: str, subject: str, text: str, html: str | None = None, headers: dict[str, str] | None = None
) -> None:
    """Send in the background so the HTTP response time does not reveal anything."""
    threading.Thread(
        target=send_email_now, args=(to, subject, text, html, headers), name="mail", daemon=True
    ).start()
