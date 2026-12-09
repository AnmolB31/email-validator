"""Newsletter subscriptions: who may be mailed, unsubscribe links, and sending.

Every newsletter email goes through send_newsletter(), which refuses addresses that
have unsubscribed. So once someone unsubscribes, nothing from the newsletter reaches
them again unless they subscribe again themselves. Account emails (verification,
password reset) are not newsletter mail and still go out.

Unsubscribe links carry an HMAC of the address, so they need no login and can't be
forged for someone else's address. They never expire (a law and inbox-provider rule).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
from datetime import datetime, timezone
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import NewsletterSubscriber
from app.services.mailer import send_email

logger = logging.getLogger(__name__)


def _normalize(email: str) -> str:
    return email.strip().lower()


def unsubscribe_token(email: str) -> str:
    key = f"{get_settings().jwt_secret}|newsletter-unsubscribe".encode()
    digest = hmac.new(key, _normalize(email).encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest[:24]).decode().rstrip("=")


def token_matches(email: str, token: str) -> bool:
    return hmac.compare_digest(unsubscribe_token(email), token or "")


def _query(email: str) -> str:
    return urlencode({"e": _normalize(email), "t": unsubscribe_token(email)})


def unsubscribe_page_url(email: str) -> str:
    """The link in the email: a page with an Unsubscribe button (link scanners that
    open every URL can't unsubscribe anyone by accident)."""
    return f"{get_settings().public_app_url}/unsubscribe?{_query(email)}"


def one_click_url(email: str) -> str:
    """For the List-Unsubscribe header: Gmail, Yahoo and Apple Mail POST here (RFC 8058)."""
    return f"{get_settings().public_api_url}/api/v1/newsletter/unsubscribe?{_query(email)}"


def is_subscribed(db: Session, email: str) -> bool:
    row = db.query(NewsletterSubscriber).filter_by(email=_normalize(email)).first()
    return row is not None and row.unsubscribed_at is None


def send_newsletter(db: Session, to: str, subject: str, text: str, html: str) -> bool:
    """Send one newsletter email, only to a current subscriber. Returns False when skipped."""
    if not is_subscribed(db, to):
        logger.info("Newsletter email not sent: %s is not subscribed (or unsubscribed)", to)
        return False
    headers = {
        "List-Unsubscribe": f"<{one_click_url(to)}>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }
    send_email(to, subject, text, html, headers)
    return True


def unsubscribe(db: Session, email: str) -> None:
    """Stop all newsletter mail to this address. Safe to repeat."""
    email = _normalize(email)
    row = db.query(NewsletterSubscriber).filter_by(email=email).first()
    if row is None:
        # Keep the opt-out on file even if the address was never stored
        row = NewsletterSubscriber(email=email)
        db.add(row)
    if row.unsubscribed_at is None:
        row.unsubscribed_at = datetime.now(timezone.utc)
        logger.info("Newsletter: %s unsubscribed", email)
    db.commit()
