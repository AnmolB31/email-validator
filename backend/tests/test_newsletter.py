"""Newsletter sign-up from the landing-page footer."""

import pytest
from fastapi.testclient import TestClient

from app import database
from app.config import get_settings
from app.models import NewsletterSubscriber
from tests.test_credits import app  # noqa: F401  (shared test database setup)

ENDPOINT = "/api/v1/newsletter"


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch):
    mails: list[tuple[str, str]] = []
    monkeypatch.setattr(
        "app.api.newsletter.send_email",
        lambda to, subject, text, html=None: mails.append((to, subject)),
    )
    return mails


def _rows(email: str) -> int:
    with database.SessionLocal() as db:
        return db.query(NewsletterSubscriber).filter_by(email=email).count()


def test_sign_up_is_saved_once_without_mail_provider(client: TestClient, sent, monkeypatch):
    monkeypatch.setattr(get_settings(), "mail_smtp_host", "")
    monkeypatch.setattr(get_settings(), "brevo_api_key", "")
    first = client.post(ENDPOINT, json={"email": "  Reader.One@Example.com "})
    again = client.post(ENDPOINT, json={"email": "reader.one@example.com"})

    assert first.status_code == again.status_code == 200
    # Same answer either way, so the form never reveals who is already subscribed
    assert first.json() == again.json() == {"message": "Thanks! You're on the list."}
    assert _rows("reader.one@example.com") == 1
    assert sent == []  # no mail provider: saved, nothing sent


def test_welcome_email_goes_out_once_when_mail_is_set_up(client: TestClient, sent, monkeypatch):
    monkeypatch.setattr(get_settings(), "mail_smtp_host", "smtp.example.com")
    client.post(ENDPOINT, json={"email": "reader.two@example.com"})
    client.post(ENDPOINT, json={"email": "reader.two@example.com"})

    assert sent == [("reader.two@example.com", f"You're subscribed to {get_settings().app_name} updates")]


@pytest.mark.parametrize("email", ["", "not-an-email", "a@", "x" * 250 + "@example.com"])
def test_invalid_addresses_are_rejected(client: TestClient, email: str):
    assert client.post(ENDPOINT, json={"email": email}).status_code == 422
