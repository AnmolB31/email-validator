import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TEST_DB = Path(__file__).resolve().parents[1] / "test_credits.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["AUTO_CREATE_SCHEMA"] = "true"
os.environ["SMTP_CHECK_ENABLED"] = "false"
os.environ["JWT_SECRET"] = "test-secret-credits"
os.environ["DATA_ENCRYPTION_KEY"] = "test-data-key-credits"
os.environ["PRIVACY_ADMIN_CAN_VIEW_ALL"] = "false"
os.environ["WELCOME_CREDITS"] = "5"
os.environ["SEED_ADMIN_CREDITS"] = "1000"
os.environ["SEED_ADMIN_EMAIL"] = "admin@example.com"
os.environ["SEED_ADMIN_PASSWORD"] = "Admin@12345"

from app.config import get_settings  # noqa: E402

get_settings.cache_clear()

import app.database as database  # noqa: E402
from app.database import Base, create_db_engine, seed_default_admin  # noqa: E402
from app import models  # noqa: E402, F401
from app.services import privacy as privacy_mod  # noqa: E402

privacy_mod._fernet.cache_clear()

if TEST_DB.exists():
    TEST_DB.unlink()

database.engine = create_db_engine()
database.SessionLocal.configure(bind=database.engine)
Base.metadata.drop_all(bind=database.engine)
Base.metadata.create_all(bind=database.engine)
seed_default_admin()

from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def _credits_settings():
    os.environ["WELCOME_CREDITS"] = "5"
    os.environ["SEED_ADMIN_CREDITS"] = "1000"
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _register(client: TestClient, email: str) -> dict[str, str]:
    username = email.split("@")[0].replace(".", "_")
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "username": username,
            "password": "Str0ng!Pass9",
            "full_name": "Tester",
        },
    )
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_welcome_credits_and_isolation(client: TestClient):
    h1 = _register(client, "cred1@example.com")
    h2 = _register(client, "cred2@example.com")
    b1 = client.get("/api/v1/credits/me", headers=h1).json()["balance"]
    b2 = client.get("/api/v1/credits/me", headers=h2).json()["balance"]
    assert b1 == 5
    assert b2 == 5

    assert client.post("/api/v1/verify", headers=h1, json={"email": "bad"}).status_code == 200
    assert client.get("/api/v1/credits/me", headers=h1).json()["balance"] == 4
    assert client.get("/api/v1/credits/me", headers=h2).json()["balance"] == 5


def test_hard_stop_when_out_of_credits(client: TestClient):
    headers = _register(client, "broke@example.com")
    for i in range(5):
        assert (
            client.post("/api/v1/verify", headers=headers, json={"email": f"x{i}"}).status_code
            == 200
        )
    assert client.get("/api/v1/credits/me", headers=headers).json()["balance"] == 0
    res = client.post("/api/v1/verify", headers=headers, json={"email": "nomore"})
    assert res.status_code == 402
    assert "Out of credits" in res.json()["detail"]


def test_admin_grant_restores_service(client: TestClient):
    user_headers = _register(client, "needtopup@example.com")
    for i in range(5):
        client.post("/api/v1/verify", headers=user_headers, json={"email": f"z{i}"})
    assert client.post("/api/v1/verify", headers=user_headers, json={"email": "x"}).status_code == 402

    admin = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "Admin@12345"},
    )
    assert admin.status_code == 200
    admin_headers = {"Authorization": f"Bearer {admin.json()['access_token']}"}
    me = client.get("/api/v1/auth/me", headers=user_headers).json()
    grant = client.post(
        "/api/v1/admin/credits/grant",
        headers=admin_headers,
        json={"user_id": me["id"], "amount": 10, "note": "Test top-up"},
    )
    assert grant.status_code == 200, grant.text
    assert grant.json()["balance"] == 10
    assert client.post("/api/v1/verify", headers=user_headers, json={"email": "ok"}).status_code == 200


def test_admin_can_grant_50000_credits_for_bulk_testing(client: TestClient):
    user_headers = _register(client, "bulkcreditstest@example.com")
    user = client.get("/api/v1/auth/me", headers=user_headers).json()
    admin = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "Admin@12345"},
    )
    admin_headers = {"Authorization": f"Bearer {admin.json()['access_token']}"}

    grant = client.post(
        "/api/v1/admin/credits/grant",
        headers=admin_headers,
        json={
            "user_id": user["id"],
            "amount": 50_000,
            "note": "50k bulk test credits",
        },
    )

    assert grant.status_code == 200, grant.text
    assert grant.json()["balance"] == 50_005
    ledger = client.get("/api/v1/credits/ledger", headers=user_headers).json()
    assert ledger["balance"] == 50_005
    assert ledger["items"][0]["delta"] == 50_000
    assert ledger["items"][0]["service_key"] == "admin_grant"


def test_bulk_rejected_when_short_on_credits(client: TestClient):
    headers = _register(client, "bulkshort@example.com")
    # welcome 5 credits; 6 unique emails need 6 credits
    csv_body = "email\n" + "\n".join(f"u{i}@example.com" for i in range(6))
    res = client.post(
        "/api/v1/bulk",
        headers=headers,
        files={"file": ("demo.csv", csv_body.encode("utf-8"), "text/csv")},
    )
    assert res.status_code == 402
    assert client.get("/api/v1/credits/me", headers=headers).json()["balance"] == 5


def test_credits_me_includes_plans(client: TestClient):
    headers = _register(client, "plans@example.com")
    me = client.get("/api/v1/credits/me", headers=headers).json()
    assert me["plan"] == "free"
    assert me["refund_unknown"] is True
    assert me["service_grants"]["verify"] is True
    assert [p["id"] for p in me["plans"]] == ["free", "starter", "growth", "business", "scale"]
    assert [(p["credits"], p["price_usd"], p["price_per_1000_usd"]) for p in me["packs"]] == [
        (1_500, 2.99, 1.99),
        (10_000, 12.99, 1.30),
        (75_000, 59.99, 0.80),
        (150_000, 99.99, 0.67),
        (500_000, 299.99, 0.60),
        (1_000_000, 449.99, 0.45),
    ]
    assert [p["id"] for p in me["packs"]][0] == "topup_1500"
    assert [p["popular"] for p in me["packs"]] == [False] * 5 + [True]


def test_admin_assign_plan_grants_monthly_credits(client: TestClient):
    user_headers = _register(client, "upgrade@example.com")
    me = client.get("/api/v1/auth/me", headers=user_headers).json()
    assert me["plan"] == "free"

    admin = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "Admin@12345"},
    )
    admin_headers = {"Authorization": f"Bearer {admin.json()['access_token']}"}
    assign = client.post(
        "/api/v1/admin/credits/assign-plan",
        headers=admin_headers,
        json={"user_id": me["id"], "plan_id": "starter", "grant_credits": True},
    )
    assert assign.status_code == 200, assign.text
    body = assign.json()
    assert body["plan"] == "starter"
    # welcome 5 + starter 25,000
    assert body["balance"] == 25_005

    credits = client.get("/api/v1/credits/me", headers=user_headers).json()
    assert credits["plan"] == "starter"
    assert credits["balance"] == 25_005


def test_admin_grant_pack_adds_pack_credits(client: TestClient):
    user_headers = _register(client, "packgrant@example.com")
    me = client.get("/api/v1/auth/me", headers=user_headers).json()
    admin = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "Admin@12345"},
    )
    admin_headers = {"Authorization": f"Bearer {admin.json()['access_token']}"}

    grant = client.post(
        "/api/v1/admin/credits/grant-pack",
        headers=admin_headers,
        json={"user_id": me["id"], "pack_id": "topup_1500"},
    )
    assert grant.status_code == 200, grant.text
    # welcome 5 + 1,500 pack credits
    assert grant.json()["balance"] == 1_505

    # The removed $9 / 100-credit pack can no longer be granted
    old = client.post(
        "/api/v1/admin/credits/grant-pack",
        headers=admin_headers,
        json={"user_id": me["id"], "pack_id": "topup_100"},
    )
    assert old.status_code == 400


def test_unknown_verify_is_refunded(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    from datetime import datetime, timezone

    from app.services.validator import ValidationResult

    headers = _register(client, "unknownrefund@example.com")
    before = client.get("/api/v1/credits/me", headers=headers).json()["balance"]

    fake = ValidationResult(
        email="maybe@example.com",
        normalized_email="maybe@example.com",
        status="unknown",
        score=40,
        risk="unknown",
        checks={
            "syntax": {"status": "pass", "reason": None},
            "domain": {"status": "pass", "reason": None},
            "mx": {"status": "pass", "hosts": [], "reason": None},
            "disposable": {"value": False},
            "role_based": {"value": False},
            "smtp": {"status": "unknown", "reason": "mocked"},
            "catch_all": {"value": None, "reason": None},
        },
        score_reasons=["mocked unknown"],
        verified_at=datetime.now(timezone.utc),
        syntax_valid=True,
        domain_valid=True,
        mx_valid=True,
        disposable=False,
        role_based=False,
        smtp_status="unknown",
        catch_all=None,
        reason="mocked",
    )

    monkeypatch.setattr("app.api.verify.validate_email_address", lambda _email: fake)
    res = client.post(
        "/api/v1/verify",
        headers=headers,
        json={"email": "maybe@example.com"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "unknown"
    after = client.get("/api/v1/credits/me", headers=headers).json()["balance"]
    assert after == before

    ledger = client.get("/api/v1/credits/ledger", headers=headers).json()["items"]
    reasons = [row["reason"] for row in ledger]
    assert any("Refund: unknown" in r for r in reasons)


# --- December 2026 price list ---------------------------------------------

# id: (name, credits / month, monthly USD, annual USD, USD per 1,000 checks)
EXPECTED_PLANS = {
    "free": ("Free", 250, 0.0, 0.0, None),
    "starter": ("Starter", 25_000, 23.99, 239.90, 0.96),
    "growth": ("Growth", 150_000, 84.99, 849.90, 0.57),
    "business": ("Business", 500_000, 249.0, 2_490.0, 0.50),
    "scale": ("Scale", 2_250_000, 899.0, 8_990.0, 0.40),
}


def test_price_list_matches_exactly(client: TestClient):
    headers = _register(client, "pricelist@example.com")
    plans = {p["id"]: p for p in client.get("/api/v1/credits/me", headers=headers).json()["plans"]}
    assert set(plans) == set(EXPECTED_PLANS)
    for plan_id, (name, credits, monthly, annual, per_1000) in EXPECTED_PLANS.items():
        p = plans[plan_id]
        assert p["name"] == name, plan_id
        assert p["monthly_credits"] == credits, plan_id
        assert p["price_usd"] == monthly, plan_id
        assert p["annual_price_usd"] == annual, plan_id
        assert p["annual_price_usd"] == round(p["price_usd"] * 10, 2), plan_id  # always 10 x monthly
        assert p["price_per_1000_usd"] == per_1000, plan_id
        assert f"{credits:,} credits / month" in p["features"], plan_id
    assert [p for p in plans.values() if p["popular"]] == [plans["growth"]]


def test_enterprise_contact_card(client: TestClient):
    headers = _register(client, "enterprise@example.com")
    ent = client.get("/api/v1/credits/me", headers=headers).json()["enterprise"]
    assert ent["name"] == "Enterprise"
    assert ent["min_monthly_credits"] == 2_250_000
    assert "Above 2,250,000 credits / month" in ent["features"]


def test_enterprise_is_not_an_assignable_plan(client: TestClient):
    me = client.get("/api/v1/auth/me", headers=_register(client, "notent@example.com")).json()
    admin = client.post(
        "/api/v1/auth/login", json={"email": "admin@example.com", "password": "Admin@12345"}
    ).json()
    res = client.post(
        "/api/v1/admin/credits/assign-plan",
        headers={"Authorization": f"Bearer {admin['access_token']}"},
        json={"user_id": me["id"], "plan_id": "enterprise", "grant_credits": True},
    )
    assert res.status_code == 422


def test_admin_can_assign_scale_and_it_refills(client: TestClient):
    from datetime import datetime, timedelta, timezone

    import app.database as database
    from app.models import User

    user_headers = _register(client, "scale@example.com")
    me = client.get("/api/v1/auth/me", headers=user_headers).json()
    admin = client.post(
        "/api/v1/auth/login", json={"email": "admin@example.com", "password": "Admin@12345"}
    ).json()
    res = client.post(
        "/api/v1/admin/credits/assign-plan",
        headers={"Authorization": f"Bearer {admin['access_token']}"},
        json={"user_id": me["id"], "plan_id": "scale", "grant_credits": True},
    )
    assert res.status_code == 200, res.text
    assert res.json()["plan"] == "scale"
    assert res.json()["balance"] == 5 + 2_250_000
    assert client.get("/api/v1/auth/me", headers=user_headers).json()["plan"] == "scale"

    # Next billing period: another 2,250,000 credits
    db = database.SessionLocal()
    user = db.get(User, me["id"])
    user.plan_period_start = datetime.now(timezone.utc) - timedelta(days=31)
    db.commit()
    db.close()
    credits = client.get("/api/v1/credits/me", headers=user_headers).json()
    assert credits["plan"] == "scale"
    assert credits["balance"] == 5 + 2 * 2_250_000


def test_existing_plan_ids_are_unchanged(client: TestClient):
    """Users already on a plan keep it: ids are stable, only values changed."""
    from app.services.credits import PLAN_IDS, plan_catalog

    assert PLAN_IDS[:4] == ("free", "starter", "growth", "business")
    assert list(plan_catalog()) == list(PLAN_IDS)


def test_plan_comparison_data(client: TestClient):
    headers = _register(client, "compare@example.com")
    me = client.get("/api/v1/credits/me", headers=headers).json()
    keys = [r["key"] for r in me["comparison_rows"]]
    assert keys and len(keys) == len(set(keys))
    plans = {p["id"]: p for p in me["plans"]}
    for p in plans.values():
        assert set(p["includes"]) <= set(keys), p["id"]
        assert p["support"], p["id"]
    # Each higher tier includes everything the one below it does
    order = ["free", "starter", "growth", "business", "scale"]
    for lower, higher in zip(order, order[1:]):
        assert set(plans[lower]["includes"]) <= set(plans[higher]["includes"]), (lower, higher)
    # Only paid plans refill monthly (free never auto-refills)
    assert "auto_refill" not in plans["free"]["includes"]
    assert all("auto_refill" in plans[p]["includes"] for p in order[1:])
    assert set(me["enterprise"]["includes"]) == set(keys)


def test_plan_feature_lists(client: TestClient):
    headers = _register(client, "planlists@example.com")
    me = client.get("/api/v1/credits/me", headers=headers).json()
    plans = {p["id"]: p for p in me["plans"]}
    # Finder and activity data cost money to run: not on Free or Starter
    for plan_id in ("free", "starter"):
        assert not {"finder", "activity"} & set(plans[plan_id]["includes"]), plan_id
    # Dedicated onboarding is Enterprise only
    assert all("onboarding" not in p["includes"] for p in plans.values())
    assert "onboarding" in me["enterprise"]["includes"]
    assert "Dedicated onboarding" in me["enterprise"]["features"]
    # The real checks are listed, and fair billing is one rule for everyone, not a plan feature
    assert all("checks" in p["includes"] for p in plans.values())
    text = " ".join(f for p in plans.values() for f in p["features"]).lower()
    for gone in ("as granted", "fair billing", "fair-billing", "onboarding (poc)"):
        assert gone not in text
    assert "mailbox (smtp)" in " ".join(plans["free"]["features"]).lower()
