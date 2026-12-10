"""Delivery results: a customer's own bounces and deliveries decide what checks cannot."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
from app.config import get_settings
from app.database import Base, get_db
from app.deps import require_end_user
from app.main import app
from app.services import delivery_history as dh
from app.services import validator
from app.services.catchall_check import CatchAllResult
from app.services.dns_check import DnsResult
from app.services.smtp_check import SmtpResult

NOW = datetime.now(timezone.utc)
MX = DnsResult(domain_ok=True, mx_ok=True, hosts=[{"host": "mx.corp-vm.com", "preference": 1}])


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/t.db", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    for i in (1, 2, 3):
        session.add(models.User(id=i, email=f"u{i}@example.com", username=f"u{i}", password_hash="x", full_name="U"))
    session.commit()
    yield session
    session.close()


def _check(email="jane@corp-vm.com", *, catch_all=None, smtp=None, dns=MX):
    smtp = smtp or SmtpResult(status="unknown", reason="unclear")
    return validator.validate_email_address(
        email, include_domain_age=False, dns_result=dns, prechecked_smtp=smtp,
        prechecked_catch_all=CatchAllResult(catch_all, "stub"),
    )


def _with(outcome, result):
    return dh.apply(result, {"jane@corp-vm.com": outcome})


def test_catch_all_address_that_got_mail_is_valid():
    before = _check(catch_all=True)
    assert before.status == "risky"
    after = _with("delivered", before)
    assert (after.status, after.confidence, after.sub_status) == ("valid", "high", "previously_delivered")


def test_catch_all_address_that_bounced_is_invalid():
    after = _with("hard_bounce", _check(catch_all=True))
    assert (after.status, after.sub_status) == ("invalid", "previously_bounced")
    assert after.send_recommendation == "do_not_send"


def test_a_definite_answer_now_beats_an_old_result():
    gone = SmtpResult(status="rejected", reason="no", confident=True, kind="mailbox_unknown")
    assert _with("delivered", _check(smtp=gone, catch_all=False)).status == "invalid"
    here = SmtpResult(status="accepted", reason="ok", confident=True)
    assert _with("hard_bounce", _check(smtp=here, catch_all=False)).status == "valid"


def test_delivery_does_not_clear_other_risks():
    result = dh.apply(_check("info@corp-vm.com"), {"info@corp-vm.com": "delivered"})
    assert result.status == "risky"
    result = dh.apply(_check("jane@mailinator.com"), {"jane@mailinator.com": "delivered"})
    assert result.status == "risky"


def test_results_are_private_to_each_account(db):
    dh.save(db, 1, [("jane@corp-vm.com", "hard_bounce", None)])
    assert dh.load(db, 1, ["Jane@Corp-VM.com"]) == {"jane@corp-vm.com": "hard_bounce"}
    assert dh.load(db, 2, ["jane@corp-vm.com"]) == {}


def test_sharing_needs_several_accounts_that_agree(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "delivery_shared_min_accounts", 2)
    dh.save(db, 1, [("jane@corp-vm.com", "hard_bounce", None)])
    assert dh.load(db, 3, ["jane@corp-vm.com"]) == {}  # one account is not enough
    dh.save(db, 2, [("jane@corp-vm.com", "hard_bounce", None)])
    assert dh.load(db, 3, ["jane@corp-vm.com"]) == {"jane@corp-vm.com": "hard_bounce"}
    dh.save(db, 2, [("jane@corp-vm.com", "delivered", None)])
    assert dh.load(db, 3, ["jane@corp-vm.com"]) == {}  # they disagree


def test_newest_result_wins_and_old_ones_expire(db):
    dh.save(db, 1, [("jane@corp-vm.com", "delivered", NOW - timedelta(days=2))])
    dh.save(db, 1, [("jane@corp-vm.com", "hard_bounce", NOW - timedelta(days=30))])  # older: ignored
    assert dh.load(db, 1, ["jane@corp-vm.com"]) == {"jane@corp-vm.com": "delivered"}
    dh.save(db, 1, [("old@corp-vm.com", "delivered", NOW - timedelta(days=91))])
    assert dh.load(db, 1, ["old@corp-vm.com"]) == {}


def test_only_a_blind_index_is_stored(db):
    dh.save(db, 1, [("jane@corp-vm.com", "delivered", None)])
    row = db.query(models.DeliveryResult).one()
    assert "jane" not in row.email_blind_index and len(row.email_blind_index) == 64


def test_api_saves_counts_and_deletes(db):
    user = db.get(models.User, 1)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_end_user] = lambda: user
    try:
        client = TestClient(app)
        res = client.post(
            "/api/v1/account/delivery-results",
            json={"results": [
                {"email": "a@corp-vm.com", "result": "delivered"},
                {"email": "b@corp-vm.com", "result": "hard_bounce"},
                {"email": "c@corp-vm.com", "result": "soft_bounce"},
                {"email": "not an email", "result": "hard_bounce"},
            ]},
        )
        assert res.json() == {"delivered": 1, "hard_bounce": 1, "saved": 2, "ignored": 2}
        assert client.get("/api/v1/account/delivery-results").json() == {"delivered": 1, "hard_bounce": 1}
        assert client.delete("/api/v1/account/delivery-results").status_code == 204
        assert client.get("/api/v1/account/delivery-results").json() == {"delivered": 0, "hard_bounce": 0}
    finally:
        app.dependency_overrides.clear()


def test_api_needs_a_signed_in_user():
    assert TestClient(app).get("/api/v1/account/delivery-results").status_code == 401
