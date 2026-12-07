"""Live exchange rates for local-currency price display (provider mocked)."""

import httpx
import pytest
from fastapi.testclient import TestClient

from app.services import fx_rates
from tests.test_credits import app  # noqa: F401  (shared test database setup)

ENDPOINT = "/api/v1/credits/fx-rates"
FEED = {
    "result": "success",
    "base_code": "USD",
    "time_last_update_utc": "Mon, 07 Dec 2026 00:02:31 +0000",
    "rates": {"USD": 1, "INR": 93.16, "EUR": 0.92, "BAD": "x"},
}


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch):
    """Counts provider calls; set `state["fail"]` to make the provider error."""
    state = {"calls": 0, "fail": False}

    def fake_get(url, timeout):
        state["calls"] += 1
        if state["fail"]:
            raise httpx.ConnectError("down")
        return httpx.Response(200, json=FEED, request=httpx.Request("GET", url))

    monkeypatch.setattr(fx_rates.httpx, "get", fake_get)
    monkeypatch.setattr(fx_rates, "_cached", None)
    monkeypatch.setattr(fx_rates, "_next_fetch", 0.0)
    return state


def test_rates_are_public_and_cached(provider):
    with TestClient(app) as client:
        first = client.get(ENDPOINT)
        second = client.get(ENDPOINT)
    assert first.status_code == 200
    body = first.json()
    assert body["base"] == "USD"
    assert body["rates"] == {"USD": 1.0, "INR": 93.16, "EUR": 0.92}
    assert body["updated_at"] == FEED["time_last_update_utc"]
    assert second.json() == body
    assert provider["calls"] == 1


def test_old_rates_kept_when_refresh_fails(provider, monkeypatch: pytest.MonkeyPatch):
    with TestClient(app) as client:
        assert client.get(ENDPOINT).status_code == 200
        provider["fail"] = True
        monkeypatch.setattr(fx_rates, "_next_fetch", 0.0)  # cache expired
        res = client.get(ENDPOINT)
    assert res.status_code == 200
    assert res.json()["rates"]["INR"] == 93.16
    assert provider["calls"] == 2


def test_unavailable_without_any_rates(provider):
    provider["fail"] = True
    with TestClient(app) as client:
        res = client.get(ENDPOINT)
    assert res.status_code == 503
