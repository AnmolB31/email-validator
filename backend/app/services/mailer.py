"""Outbound transactional email (password reset) over any SMTP relay."""

from __future__ import annotations

import logging
import smtplib
import ssl
import threading
from email.message import EmailMessage
from email.utils import make_msgid

from app.config import get_settings

logger = logging.getLogger("vali-mail.mail")


def _build(to: str, subject: str, text: str, html: str | None) -> EmailMessage:
    settings = get_settings()
    msg = EmailMessage()
    msg["From"] = settings.mail_from
    msg["To"] = to
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=settings.mail_from.rsplit("@", 1)[-1].strip("> "))
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    return msg


def send_email_now(to: str, subject: str, text: str, html: str | None = None) -> bool:
    """Send synchronously. Returns False (and logs) on failure; never raises."""
    settings = get_settings()
    if not settings.mail_enabled:
        logger.warning("MAIL_SMTP_HOST not set; email to %s not sent (%s)", to, subject)
        return False
    msg = _build(to, subject, text, html)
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


def send_email(to: str, subject: str, text: str, html: str | None = None) -> None:
    """Send in the background so the HTTP response time does not reveal anything."""
    threading.Thread(
        target=send_email_now, args=(to, subject, text, html), name="mail", daemon=True
    ).start()
