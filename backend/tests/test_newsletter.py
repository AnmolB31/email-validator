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
        "app.services.newsletter.send_email",
        lambda to, subject, text, html=None, headers=None: mails.append((to, subject)),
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

    assert sent == [("reader.two@example.com", f"Welcome to {get_settings().app_name}: you're on the list")]


def test_welcome_email_is_branded_safe_and_up_to_date(monkeypatch):
    from app.services import newsletter_email

    monkeypatch.setattr(get_settings(), "frontend_base_url", "https://app.example.com")
    monkeypatch.setattr(newsletter_email, "free_monthly_credits", lambda: 1234)
    subject, text, html = newsletter_email.welcome_email("o'neil+<x>@example.com")

    # Links and images point at the live site; images are PNG/JPEG (no SVG/WebP in mail apps)
    assert 'href="https://app.example.com/register"' in html
    assert 'src="https://app.example.com/email/logo.png"' in html
    assert 'src="https://app.example.com/email/welcome-hero.jpg"' in html
    # The free credits follow Admin → Plans & pricing
    assert "1,234 credits every month" in html and "1,234 verification credits" in text
    # The subscriber's address is escaped, never raw HTML
    assert "&lt;x&gt;" in html and "<x>" not in html
    # Plain-text twin and an unsubscribe route in both
    assert "Unsubscribe" in html and "unsubscribe" in text.lower()
    assert "https://app.example.com/register" in text


def test_welcome_email_images_exist():
    from pathlib import Path

    public = Path(__file__).resolve().parents[2] / "frontend" / "public" / "email"
    assert (public / "logo.png").stat().st_size > 0
    assert (public / "welcome-hero.jpg").stat().st_size > 0


@pytest.mark.parametrize("email", ["", "not-an-email", "a@", "x" * 250 + "@example.com"])
def test_invalid_addresses_are_rejected(client: TestClient, email: str):
    assert client.post(ENDPOINT, json={"email": email}).status_code == 422


# --- Unsubscribe ---------------------------------------------------------------

from app.services import newsletter  # noqa: E402

UNSUB = "/api/v1/newsletter/unsubscribe"


def _link(email: str) -> dict:
    return {"e": email, "t": newsletter.unsubscribe_token(email)}


def _unsubscribed_at(email: str):
    with database.SessionLocal() as db:
        return db.query(NewsletterSubscriber).filter_by(email=email).one().unsubscribed_at


def test_unsubscribed_addresses_get_no_more_newsletter_mail(client: TestClient, sent, monkeypatch):
    monkeypatch.setattr(get_settings(), "mail_smtp_host", "smtp.example.com")
    client.post(ENDPOINT, json={"email": "leaver@example.com"})
    assert len(sent) == 1  # welcome email

    res = client.post(UNSUB, params=_link("leaver@example.com"))
    assert res.status_code == 200 and "unsubscribed" in res.json()["message"]
    assert _unsubscribed_at("leaver@example.com") is not None
    # Repeating is harmless
    assert client.post(UNSUB, params=_link("leaver@example.com")).status_code == 200

    # Every newsletter send is refused from now on
    with database.SessionLocal() as db:
        assert newsletter.send_newsletter(db, "leaver@example.com", "News", "text", "<p>html</p>") is False
    assert len(sent) == 1


def test_one_click_unsubscribe_from_mail_apps(client: TestClient):
    client.post(ENDPOINT, json={"email": "oneclick@example.com"})
    # RFC 8058: the mail app POSTs this form body to the List-Unsubscribe address
    res = client.post(
        UNSUB,
        params=_link("oneclick@example.com"),
        content="List-Unsubscribe=One-Click",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert res.status_code == 200
    assert _unsubscribed_at("oneclick@example.com") is not None


def test_links_cannot_be_forged_or_reused_for_another_address(client: TestClient):
    client.post(ENDPOINT, json={"email": "victim@example.com"})
    for params in (
        {"e": "victim@example.com", "t": "made-up"},
        {"e": "victim@example.com", "t": newsletter.unsubscribe_token("attacker@example.com")},
    ):
        res = client.post(UNSUB, params=params)
        assert res.status_code == 400
    assert _unsubscribed_at("victim@example.com") is None


def test_opening_the_link_never_unsubscribes_or_mints_a_token(client: TestClient):
    client.post(ENDPOINT, json={"email": "scanner@example.com"})
    res = client.get(UNSUB, params={"e": "scanner@example.com"}, follow_redirects=False)
    assert res.status_code == 303
    location = res.headers["location"]
    assert "/unsubscribe?" in location and "t=" in location
    assert newsletter.unsubscribe_token("scanner@example.com") not in location
    assert _unsubscribed_at("scanner@example.com") is None


def test_subscribing_again_after_unsubscribing_works(client: TestClient, sent, monkeypatch):
    monkeypatch.setattr(get_settings(), "mail_smtp_host", "smtp.example.com")
    client.post(ENDPOINT, json={"email": "comeback@example.com"})
    client.post(UNSUB, params=_link("comeback@example.com"))
    res = client.post(ENDPOINT, json={"email": "comeback@example.com"})
    assert res.json() == {"message": "Thanks! You're on the list."}
    assert _unsubscribed_at("comeback@example.com") is None
    assert [to for to, _ in sent] == ["comeback@example.com", "comeback@example.com"]  # welcome again
    assert _rows("comeback@example.com") == 1


def test_newsletter_mail_carries_one_click_unsubscribe_headers(client: TestClient, monkeypatch):
    calls: list[dict] = []
    monkeypatch.setattr(
        "app.services.newsletter.send_email",
        lambda to, subject, text, html=None, headers=None: calls.append(headers or {}),
    )
    monkeypatch.setattr(get_settings(), "mail_smtp_host", "smtp.example.com")
    monkeypatch.setattr(get_settings(), "frontend_base_url", "https://app.example.com")
    client.post(ENDPOINT, json={"email": "headers@example.com"})
    assert calls[0]["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    assert calls[0]["List-Unsubscribe"].startswith("<https://app.example.com/api/v1/newsletter/unsubscribe?e=headers%40example.com&t=")
    # The link in the email body opens the confirm page with the same token
    from app.services.newsletter_email import welcome_email

    _, text, _ = welcome_email("headers@example.com")
    page = newsletter.unsubscribe_page_url("headers@example.com")
    assert page.startswith("https://app.example.com/unsubscribe?") and page in text

