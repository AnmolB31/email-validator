"""Admin → Plans & pricing: admins set plan and pack prices; customers see them."""

import pytest
from fastapi.testclient import TestClient

from app.services import credits as credits_mod
from tests.test_credits import _register, app  # noqa: F401  (shared test database setup)


@pytest.fixture
def client():
    credits_mod.clear_price_cache()
    with TestClient(app) as c:
        yield c
        # Back to defaults, so other tests see the built-in prices
        admin = _admin(c)
        ids = [item["id"] for item in c.get("/api/v1/admin/pricing", headers=admin).json()["items"]]
        c.put("/api/v1/admin/pricing", headers=admin, json={"prices": {i: None for i in ids}})
    credits_mod.clear_price_cache()


def _admin(client: TestClient) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "Admin@12345"})
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _items(client: TestClient, headers) -> dict[str, dict]:
    res = client.get("/api/v1/admin/pricing", headers=headers)
    assert res.status_code == 200, res.text
    return {item["id"]: item for item in res.json()["items"]}


def test_lists_every_paid_plan_and_pack_with_defaults(client):
    items = _items(client, _admin(client))
    assert [i for i in items if i.startswith("plan:")] == [
        "plan:starter", "plan:growth", "plan:business", "plan:scale"
    ]  # the Free plan is never priced
    assert len([i for i in items if i.startswith("pack:")]) == len(credits_mod.PACKS)
    assert items["plan:starter"]["price_usd"] == items["plan:starter"]["default_price_usd"] == 23.99
    assert items["pack:topup_1500"]["credits"] == 1500


def test_new_prices_reach_customers(client):
    admin = _admin(client)
    res = client.put(
        "/api/v1/admin/pricing",
        headers=admin,
        json={"prices": {"plan:starter": 29.999, "pack:topup_10000": 14.5}},
    )
    assert res.status_code == 200, res.text
    items = {i["id"]: i for i in res.json()["items"]}
    assert items["plan:starter"]["price_usd"] == 30.0  # rounded to cents
    assert items["plan:starter"]["default_price_usd"] == 23.99

    me = client.get("/api/v1/credits/me", headers=_register(client, "pricing-buyer@example.com")).json()
    starter = next(p for p in me["plans"] if p["id"] == "starter")
    assert starter["price_usd"] == 30.0
    assert starter["annual_price_usd"] == 300.0  # always 10 × monthly
    assert starter["price_per_1000_usd"] == round(30.0 / starter["monthly_credits"] * 1000, 2)
    pack = next(p for p in me["packs"] if p["id"] == "topup_10000")
    assert (pack["price_usd"], pack["price_per_1000_usd"]) == (14.5, 1.45)
    growth = next(p for p in me["plans"] if p["id"] == "growth")
    assert growth["price_usd"] == 84.99  # untouched items keep their price


def test_reset_and_default_price_remove_the_override(client):
    admin = _admin(client)
    client.put("/api/v1/admin/pricing", headers=admin, json={"prices": {"plan:growth": 99.0, "plan:scale": 999.0}})
    res = client.put(
        "/api/v1/admin/pricing", headers=admin, json={"prices": {"plan:growth": None, "plan:scale": 899.0}}
    )
    items = {i["id"]: i for i in res.json()["items"]}
    assert items["plan:growth"]["price_usd"] == 84.99
    assert items["plan:scale"]["price_usd"] == 899.0
    from app import database
    from app.models import PriceOverride

    with database.SessionLocal() as db:
        assert db.query(PriceOverride).count() == 0


@pytest.mark.parametrize(
    ("prices", "code"),
    [
        ({"plan:starter": 0}, 400),
        ({"plan:starter": -5}, 400),
        ({"plan:starter": 2_000_000}, 400),
        ({"plan:free": 10}, 400),
        ({"pack:topup_123": 10}, 400),
        ({"plan:starter": "abc"}, 422),
        ({}, 422),
    ],
)
def test_rejects_bad_prices(client, prices, code):
    admin = _admin(client)
    res = client.put("/api/v1/admin/pricing", headers=admin, json={"prices": prices})
    assert res.status_code == code, res.text
    assert _items(client, admin)["plan:starter"]["price_usd"] == 23.99  # nothing saved


def test_bad_item_saves_nothing_from_the_same_request(client):
    admin = _admin(client)
    res = client.put(
        "/api/v1/admin/pricing", headers=admin, json={"prices": {"plan:starter": 25.0, "plan:growth": 0}}
    )
    assert res.status_code == 400
    assert _items(client, admin)["plan:starter"]["price_usd"] == 23.99


def test_only_admins(client):
    user = _register(client, "pricing-user@example.com")
    assert client.get("/api/v1/admin/pricing", headers=user).status_code == 403
    res = client.put("/api/v1/admin/pricing", headers=user, json={"prices": {"plan:starter": 1.0}})
    assert res.status_code == 403


def test_public_catalog_shows_current_prices_without_sign_in(client):
    client.put("/api/v1/admin/pricing", headers=_admin(client), json={"prices": {"plan:starter": 19.0}})
    res = client.get("/api/v1/credits/catalog")  # no Authorization header
    assert res.status_code == 200, res.text
    data = res.json()
    me = client.get("/api/v1/credits/me", headers=_register(client, "catalog-check@example.com")).json()
    assert data["plans"] == me["plans"] and data["packs"] == me["packs"]
    assert next(p for p in data["plans"] if p["id"] == "starter")["price_usd"] == 19.0
    assert "balance" not in data and "service_grants" not in data  # nothing account-specific
