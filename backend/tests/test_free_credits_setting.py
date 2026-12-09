"""Admin → Plans & pricing: the Free plan's monthly credits (sign-up grant + monthly top-up)."""

import pytest
from fastapi.testclient import TestClient

from app.services.credits import clear_price_cache
from tests.test_free_and_annual import _admin, _balance, _last_month, _set_period_start, _user_id
from tests.test_credits import _register, app  # noqa: F401  (shared test database setup)

URL = "/api/v1/admin/free-credits"


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c
        # Back to the defaults for the other tests that share this database
        c.put(URL, headers=_admin(c), json={"credits": None})
        clear_price_cache()


def _free_plan(client: TestClient) -> dict:
    plans = client.get("/api/v1/credits/catalog").json()["plans"]
    return next(p for p in plans if p["id"] == "free")


def test_admin_sees_the_default(client: TestClient):
    res = client.get(URL, headers=_admin(client))
    assert res.status_code == 200
    assert res.json() == {"credits": 250, "default_credits": 250, "customized": False, "cache_seconds": 30}


def test_new_amount_applies_to_signups_monthly_top_ups_and_the_pricing_page(client: TestClient):
    admin = _admin(client)
    res = client.put(URL, headers=admin, json={"credits": 400})
    assert res.status_code == 200 and res.json()["credits"] == 400 and res.json()["customized"] is True

    # Pricing page
    free = _free_plan(client)
    assert free["monthly_credits"] == 400 and "400 credits / month" in free["features"]

    # A new account starts with the new amount
    headers = _register(client, "freesetting1@example.com")
    assert _balance(client, headers) == 400

    # An existing Free account is topped up to it on the 1st (no rollover above it)
    uid = _user_id(client, headers)
    client.post("/api/v1/verify", headers=headers, json={"email": "not-an-email"})
    _set_period_start(uid, _last_month())
    assert _balance(client, headers) == 400


def test_lowering_it_never_takes_credits_away(client: TestClient):
    admin = _admin(client)
    client.put(URL, headers=admin, json={"credits": 300})
    headers = _register(client, "freesetting2@example.com")
    assert _balance(client, headers) == 300

    client.put(URL, headers=admin, json={"credits": 100})
    uid = _user_id(client, headers)
    _set_period_start(uid, _last_month())
    assert _balance(client, headers) == 300  # above the new allotment: kept as is


def test_reset_goes_back_to_the_default(client: TestClient):
    admin = _admin(client)
    client.put(URL, headers=admin, json={"credits": 999})
    res = client.put(URL, headers=admin, json={"credits": None})
    assert res.json() == {"credits": 250, "default_credits": 250, "customized": False, "cache_seconds": 30}
    assert _free_plan(client)["monthly_credits"] == 250


@pytest.mark.parametrize("bad", [-1, 1_000_001, "lots", 2.5])
def test_rejects_bad_amounts(client: TestClient, bad):
    assert client.put(URL, headers=_admin(client), json={"credits": bad}).status_code == 422


def test_only_admins(client: TestClient):
    headers = _register(client, "freesetting3@example.com")
    assert client.get(URL, headers=headers).status_code == 403
    assert client.put(URL, headers=headers, json={"credits": 5000}).status_code == 403
