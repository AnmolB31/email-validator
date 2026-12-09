"""Newsletter sign-up from the landing-page footer (no account needed)."""

from html import escape

from fastapi import APIRouter, Depends
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import NewsletterSubscriber
from app.schemas import MessageResponse, NewsletterRequest
from app.services.mailer import send_email

router = APIRouter(prefix="/api/v1/newsletter", tags=["newsletter"])

# Same answer for new and existing addresses, so nobody can test who is subscribed
SUBSCRIBED = "Thanks! You're on the list."


@router.post("", response_model=MessageResponse)
def subscribe(payload: NewsletterRequest, db: Session = Depends(get_db)) -> MessageResponse:
    email = str(payload.email).strip().lower()
    if db.query(NewsletterSubscriber.id).filter_by(email=email).first():
        return MessageResponse(message=SUBSCRIBED)
    db.add(NewsletterSubscriber(email=email))
    try:
        db.commit()
    except IntegrityError:  # the same address sent twice at once
        db.rollback()
        return MessageResponse(message=SUBSCRIBED)

    # Sign-ups are always saved; the welcome email goes out once a mail provider is set
    settings = get_settings()
    if settings.mail_enabled:
        name = settings.app_name
        text = (
            f"Thanks for subscribing to {name} updates.\n\n"
            "We'll write now and then with product news and tips for cleaner email lists.\n\n"
            "Didn't sign up, or changed your mind? Reply to this email with \"unsubscribe\".\n"
        )
        html = (
            f"<p>Thanks for subscribing to {escape(name)} updates.</p>"
            "<p>We'll write now and then with product news and tips for cleaner email lists.</p>"
            "<p>Didn't sign up, or changed your mind? Reply to this email with "
            "&ldquo;unsubscribe&rdquo;.</p>"
        )
        send_email(email, f"You're subscribed to {name} updates", text, html)
    return MessageResponse(message=SUBSCRIBED)
