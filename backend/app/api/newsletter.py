"""Newsletter sign-up from the landing-page footer, and unsubscribe (no account needed)."""

from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import NewsletterSubscriber
from app.schemas import MessageResponse, NewsletterRequest
from app.services import newsletter
from app.services.newsletter_email import welcome_email

router = APIRouter(prefix="/api/v1/newsletter", tags=["newsletter"])

# Same answer for new and existing addresses, so nobody can test who is subscribed
SUBSCRIBED = "Thanks! You're on the list."
UNSUBSCRIBED = "You're unsubscribed. We won't send you newsletter emails anymore."
BAD_LINK = "This unsubscribe link is incomplete or has been changed. Please use the link from the latest email."


@router.post("", response_model=MessageResponse)
def subscribe(payload: NewsletterRequest, db: Session = Depends(get_db)) -> MessageResponse:
    email = str(payload.email).strip().lower()
    row = db.query(NewsletterSubscriber).filter_by(email=email).first()
    if row is not None:
        if row.unsubscribed_at is None:
            return MessageResponse(message=SUBSCRIBED)
        row.unsubscribed_at = None  # they asked to subscribe again
    else:
        db.add(NewsletterSubscriber(email=email))
    try:
        db.commit()
    except IntegrityError:  # the same address sent twice at once
        db.rollback()
        return MessageResponse(message=SUBSCRIBED)

    # Sign-ups are always saved; the welcome email goes out once a mail provider is set
    if get_settings().mail_enabled:
        newsletter.send_newsletter(db, email, *welcome_email(email))
    return MessageResponse(message=SUBSCRIBED)


@router.post("/unsubscribe", response_model=MessageResponse)
def unsubscribe(
    e: str = Query(..., max_length=320),
    t: str = Query(..., max_length=100),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """The Unsubscribe button on /unsubscribe, and one-click unsubscribe from mail apps
    (RFC 8058: they POST "List-Unsubscribe=One-Click" here; the body is not needed)."""
    if not newsletter.token_matches(e, t):
        raise HTTPException(status_code=400, detail=BAD_LINK)
    newsletter.unsubscribe(db, e)
    return MessageResponse(message=UNSUBSCRIBED)


@router.get("/unsubscribe", include_in_schema=False)
def unsubscribe_page(e: str = Query("", max_length=320), t: str = Query("", max_length=100)) -> RedirectResponse:
    """Older mail apps open the List-Unsubscribe address instead of POSTing to it:
    send them to the page with the button (opening a link never unsubscribes)."""
    # Pass the link's own token through: never mint a new one here
    query = urlencode({"e": e, "t": t})
    return RedirectResponse(f"{get_settings().public_app_url}/unsubscribe?{query}", status_code=303)
