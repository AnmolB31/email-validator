"""Enterprise "Contact team" requests from the pricing page."""

import pytest
from fastapi.testclient import TestClient

from tests.test_credits import _register, app  # noqa: F401  (shared test database setup)

ENDPOINT = "/api/v1/credits/enterprise-inquiry"
VALID = {
    "name": "Ada Lovelace",
    "email": "ada@bigco.example",
    "company": "BigCo",
    "monthly_volume": "5M-10M",
    "message": "We verify about 6M addresses a month.",
}


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch):
    mails: list[tuple[str, str, str]] = []
    monkeypatch.setattr(
        "app.services.enterprise.send_email",
        lambda to, subject, text, html=None: mails.append((to, subject, text)),
    )
    return mails


def _admin(client: TestClient) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/login", json={"email": "admin@example.com", "password": "Admin@12345"}
    )
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_inquiry_is_saved_notified_and_listed_for_admin(client: TestClient, sent):
    headers = _register(client, "enterprise1@example.com")
    res = client.post(ENDPOINT, headers=headers, json={**VALID, "company": "  Big\nCo  "})
    assert res.status_code == 201, res.text
    assert res.json()["id"] > 0

    # The sales inbox (seed admin when SALES_CONTACT_EMAIL is empty) is notified;
    # line breaks in the company name never reach the subject.
    assert len(sent) == 1
    to, subject, text = sent[0]
    assert to == "admin@example.com"
    assert subject == "Enterprise request: Big Co"
    assert "ada@bigco.example" in text and "5M – 10M" in text and "6M addresses" in text

    listed = client.get("/api/v1/admin/enterprise-inquiries", headers=_admin(client)).json()
    row = next(i for i in listed["items"] if i["id"] == res.json()["id"])
    assert row["company"] == "Big Co"
    assert row["monthly_volume"] == "5M-10M"


def test_inquiry_validation(client: TestClient, sent):
    headers = _register(client, "enterprise2@example.com")
    # Signed in only by the session cookie: a write without the CSRF header is refused
    assert client.post(ENDPOINT, json=VALID).status_code == 403
    client.cookies.clear()
    assert client.post(ENDPOINT, json=VALID).status_code == 401
    for bad in (
        {"monthly_volume": "1M"},
        {"email": "not-an-email"},
        {"name": "   "},
        {"company": ""},
        {"message": "x" * 2001},
    ):
        assert client.post(ENDPOINT, headers=headers, json={**VALID, **bad}).status_code == 422
    assert sent == []


def test_inquiry_daily_limit(client: TestClient, sent):
    headers = _register(client, "enterprise3@example.com")
    for _ in range(3):
        assert client.post(ENDPOINT, headers=headers, json=VALID).status_code == 201
    assert client.post(ENDPOINT, headers=headers, json=VALID).status_code == 429
    assert len(sent) == 3


def test_admin_list_requires_admin(client: TestClient):
    headers = _register(client, "enterprise4@example.com")
    assert client.get("/api/v1/admin/enterprise-inquiries", headers=headers).status_code == 403


def test_deleting_user_removes_their_inquiries(client: TestClient, sent):
    headers = _register(client, "enterprise5@example.com")
    inquiry_id = client.post(ENDPOINT, headers=headers, json=VALID).json()["id"]
    user_id = client.get("/api/v1/auth/me", headers=headers).json()["id"]
    admin = _admin(client)
    assert client.delete(f"/api/v1/admin/users/{user_id}", headers=admin).status_code == 200
    ids = [i["id"] for i in client.get("/api/v1/admin/enterprise-inquiries", headers=admin).json()["items"]]
    assert inquiry_id not in ids
