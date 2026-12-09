"""Location (city, region, country) next to sign-in IP addresses."""

import httpx
import pytest
from fastapi.testclient import TestClient

from app import database
from app.config import get_settings
from app.models import AccountEvent, AuthSession
from app.services import geoip
from tests.test_credits import _register, app  # noqa: F401  (shared test database setup)

# Shaped like real DB-IP City Lite records
RECORDS = {
    "81.2.69.142": {
        "city": {"names": {"en": "London"}},
        "subdivisions": [{"names": {"en": "England"}}],
        "country": {"iso_code": "GB", "names": {"en": "United Kingdom"}},
    },
    "103.252.170.59": {
        "city": {"names": {"en": "Nagpur"}},
        "subdivisions": [{"names": {"en": "Maharashtra"}}],
        "country": {"iso_code": "IN", "names": {"en": "India"}},
    },
    "8.20.0.1": {"city": {"names": {"en": "Singapore"}}, "subdivisions": [{"names": {"en": "Singapore"}}], "country": {"names": {"en": "Singapore"}}},
    "9.9.9.9": {"country": {"names": {"en": "Switzerland"}}},
}


class FakeReader:
    def get(self, ip):
        return RECORDS.get(ip)

    def close(self):
        pass


@pytest.fixture
def geo(monkeypatch):
    monkeypatch.setenv("GEOIP_ENABLED", "true")
    get_settings.cache_clear()
    monkeypatch.setattr(geoip, "_reader", FakeReader())
    monkeypatch.setattr(geoip, "_open_reader", lambda: geoip._reader)
    geoip._cached_location.cache_clear()
    yield
    geoip._cached_location.cache_clear()
    get_settings.cache_clear()


def test_city_region_country(geo):
    assert geoip.locate("81.2.69.142") == "London, England, United Kingdom"
    assert geoip.locate("103.252.170.59") == "Nagpur, Maharashtra, India"
    assert geoip.locate("8.20.0.1") == "Singapore"  # no "Singapore, Singapore, Singapore"
    assert geoip.locate("9.9.9.9") == "Switzerland"  # country-only record


@pytest.mark.parametrize("ip", ["::1", "127.0.0.1", "10.1.2.3", "192.168.1.20", "fd00::1"])
def test_private_addresses_are_local(geo, ip):
    assert geoip.locate(ip) == "Local network"


@pytest.mark.parametrize("ip", [None, "", "testclient", "999.1.1.1", "1.2.3.4"])
def test_unknown_or_invalid_gives_nothing(geo, ip):
    assert geoip.locate(ip) is None


def test_off_or_not_downloaded(geo, monkeypatch):
    monkeypatch.setattr(geoip, "_open_reader", lambda: None)
    assert geoip.locate("81.2.69.142") is None  # database not downloaded yet
    monkeypatch.setenv("GEOIP_ENABLED", "false")
    get_settings.cache_clear()
    assert geoip.locate("::1") is None


def test_failed_download_keeps_the_old_file(tmp_path, monkeypatch):
    monkeypatch.setattr(geoip, "GEOIP_DIR", tmp_path)
    monkeypatch.setattr(geoip, "DB_FILE", tmp_path / "dbip-city-lite.mmdb")
    geoip.DB_FILE.write_bytes(b"old database")

    def broken(*args, **kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(geoip.httpx, "stream", broken)
    assert geoip.download_database() is False
    assert geoip.DB_FILE.read_bytes() == b"old database"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["dbip-city-lite.mmdb"]  # no leftovers


def test_sessions_and_account_history_show_the_location(geo):
    with TestClient(app) as client:
        user = _register(client, "geo-user@example.com")
        with database.SessionLocal() as db:
            for row in db.query(AuthSession).all() + db.query(AccountEvent).all():
                row.ip_address = "103.252.170.59"
            db.commit()
        admin = client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "Admin@12345"})
        headers = {"Authorization": f"Bearer {admin.json()['access_token']}"}
        sessions = client.get("/api/v1/admin/sessions", headers=headers).json()["items"]
        mine = next(s for s in sessions if s["user_email"] == "geo-user@example.com")
        assert (mine["ip_address"], mine["location"]) == ("103.252.170.59", "Nagpur, Maharashtra, India")
        events = client.get("/api/v1/account/events", headers=user).json()
        assert events and all(e["location"] == "Nagpur, Maharashtra, India" for e in events)
