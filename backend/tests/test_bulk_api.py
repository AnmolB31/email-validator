"""End-to-end bulk API: upload -> progress -> downloads (CSV, filtered CSV, XLSX) -> preview."""

from __future__ import annotations

import io
import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TEST_DB = Path(__file__).resolve().parents[1] / "test_bulk_api.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["AUTO_CREATE_SCHEMA"] = "true"
os.environ["JWT_SECRET"] = "test-secret-bulk"
os.environ["DATA_ENCRYPTION_KEY"] = "test-data-key-bulk"
os.environ["WELCOME_CREDITS"] = "5"

from app.config import get_settings  # noqa: E402

get_settings.cache_clear()

import app.database as database  # noqa: E402
from app import models  # noqa: E402, F401
from app.database import Base, create_db_engine, seed_default_admin  # noqa: E402
from app.services import privacy as privacy_mod  # noqa: E402

privacy_mod._fernet.cache_clear()
if TEST_DB.exists():
    TEST_DB.unlink()
database.engine = create_db_engine()
database.SessionLocal.configure(bind=database.engine)
Base.metadata.drop_all(bind=database.engine)
Base.metadata.create_all(bind=database.engine)
seed_default_admin()

from app.api import bulk  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.services import bulk_engine as be  # noqa: E402
from app.services.credits import credit, get_balance  # noqa: E402
from app.services.dns_check import DnsResult  # noqa: E402


def _fake_dns(domain: str) -> DnsResult:
    if domain.startswith("dead"):
        return DnsResult(
            domain_ok=False,
            mx_ok=False,
            domain_reason="Domain does not exist (NXDOMAIN)",
            mx_reason="No MX",
        )
    return DnsResult(domain_ok=True, mx_ok=True, hosts=[{"host": "127.0.0.1", "preference": 1}])


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SMTP_CHECK_ENABLED", "false")
    monkeypatch.setenv("VALID_REQUIRES_SMTP_CONFIRMATION", "false")
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "100000")
    get_settings.cache_clear()
    monkeypatch.setattr(bulk, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setattr(bulk, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(be, "check_dns_mx", _fake_dns)
    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()


def _user(client: TestClient, email: str, credits: int = 1000) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "username": email.split("@")[0].replace(".", "_"),
            "password": "Str0ng!Pass9",
            "full_name": "Bulk Tester",
        },
    )
    assert res.status_code == 201, res.text
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}
    db = database.SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).one()
        if credits:
            credit(db, user, credits, reason="test top-up")
    finally:
        db.close()
    return headers


def _wait(client, headers, job_id, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/api/v1/bulk/{job_id}", headers=headers).json()
        if job["status"] in {"completed", "failed", "cancelled"}:
            return job
        time.sleep(0.1)
    raise AssertionError(f"job did not finish: {job}")


CSV = (
    "Name;Email Address;Company\n"
    "Priya;priya.sharma@gmail.com;A\n"
    "Rahul;rahul@acme-corp.com;B\n"
    "Dup;PRIYA.SHARMA@gmail.com;A\n"
    "Bad;not-an-email;C\n"
    "Gone;someone@deadzone-xyz.com;D\n"
    "Info;info@acme-corp.com;E\n"
    "Temp;x@mailinator.com;F\n"
)


def test_bulk_full_flow_shows_valid_rows(client):
    headers = _user(client, "bulkflow@example.com")
    res = client.post(
        "/api/v1/bulk",
        headers=headers,
        files={"file": ("contacts.csv", CSV.encode(), "text/csv")},
    )
    assert res.status_code == 200, res.text
    created = res.json()
    assert created["total"] == 6 and created["duplicates_removed"] == 1

    job = _wait(client, headers, created["job_id"])
    assert job["status"] == "completed"
    assert job["processed"] == 6
    assert job["valid_count"] == 2  # gmail + acme-corp
    assert job["invalid_count"] == 2
    assert job["risky_count"] == 2
    assert job["download_ready"] and job["xlsx_ready"]
    assert job["elapsed_seconds"] is not None

    # Full CSV keeps upload order and has a status + confidence column
    full = client.get(f"/api/v1/bulk/{created['job_id']}/download", headers=headers)
    assert full.status_code == 200
    lines = full.text.strip().splitlines()
    assert lines[0].startswith("email,status,confidence,score")
    assert [line.split(",")[0] for line in lines[1:]] == [
        "priya.sharma@gmail.com",
        "rahul@acme-corp.com",
        "not-an-email",
        "someone@deadzone-xyz.com",
        "info@acme-corp.com",
        "x@mailinator.com",
    ]

    valid = client.get(
        f"/api/v1/bulk/{created['job_id']}/download?status=valid", headers=headers
    )
    assert valid.status_code == 200
    valid_rows = valid.text.strip().splitlines()[1:]
    assert len(valid_rows) == 2 and all(",valid," in r for r in valid_rows)

    xlsx = client.get(
        f"/api/v1/bulk/{created['job_id']}/download?format=xlsx", headers=headers
    )
    assert xlsx.status_code == 200
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(xlsx.content), read_only=True)
    assert wb.sheetnames == ["Summary", "All results", "Valid", "Risky", "Invalid", "Unknown"]
    assert len(list(wb["Valid"].iter_rows(values_only=True))) == 3  # header + 2
    assert len(list(wb["All results"].iter_rows(values_only=True))) == 7

    preview = client.get(
        f"/api/v1/bulk/{created['job_id']}/preview?status=valid", headers=headers
    ).json()
    assert preview["total"] == 2
    assert {r["email"] for r in preview["rows"]} == {
        "priya.sharma@gmail.com",
        "rahul@acme-corp.com",
    }

    listing = client.get("/api/v1/bulk", headers=headers).json()
    assert listing[0]["job_id"] == created["job_id"]


def test_bulk_xlsx_upload(client):
    from openpyxl import Workbook

    headers = _user(client, "bulkxlsx@example.com")
    wb = Workbook()
    ws = wb.active
    ws.append(["E-mail", "Name"])
    ws.append(["one@acme-corp.com", "One"])
    ws.append(["two.person@gmail.com", "Two"])
    buf = io.BytesIO()
    wb.save(buf)
    res = client.post(
        "/api/v1/bulk",
        headers=headers,
        files={"file": ("list.xlsx", buf.getvalue(), "application/octet-stream")},
    )
    assert res.status_code == 200, res.text
    job = _wait(client, headers, res.json()["job_id"])
    assert job["valid_count"] == 2


def test_other_users_cannot_read_job(client):
    owner = _user(client, "owner1@example.com")
    other = _user(client, "other1@example.com")
    res = client.post(
        "/api/v1/bulk",
        headers=owner,
        files={"file": ("a.csv", b"email\na@acme-corp.com\n", "text/csv")},
    )
    job_id = res.json()["job_id"]
    _wait(client, owner, job_id)
    assert client.get(f"/api/v1/bulk/{job_id}", headers=other).status_code == 404
    assert client.get(f"/api/v1/bulk/{job_id}/download", headers=other).status_code == 404


def test_insufficient_credits_rejected(client):
    headers = _user(client, "poor@example.com", credits=0)
    body = "email\n" + "".join(f"u{i}@acme-corp.com\n" for i in range(100))
    res = client.post(
        "/api/v1/bulk", headers=headers, files={"file": ("a.csv", body.encode(), "text/csv")}
    )
    assert res.status_code == 402


def test_cancel_pending_job_refunds(client, monkeypatch):
    headers = _user(client, "canceller@example.com", credits=100)
    # Keep the job pending: don't let the worker pick it up
    monkeypatch.setattr(bulk, "submit_job", lambda job_id: None)
    res = client.post(
        "/api/v1/bulk",
        headers=headers,
        files={"file": ("a.csv", b"email\na@acme-corp.com\nb@acme-corp.com\n", "text/csv")},
    )
    job_id = res.json()["job_id"]
    db = database.SessionLocal()
    try:
        uid = db.query(User).filter(User.email == "canceller@example.com").one().id
        before = get_balance(db, uid)
    finally:
        db.close()
    cancelled = client.post(f"/api/v1/bulk/{job_id}/cancel", headers=headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    db = database.SessionLocal()
    try:
        assert get_balance(db, uid) == before + 2
    finally:
        db.close()


def test_worker_does_not_run_job_cancelled_while_queued(client, monkeypatch):
    """Cancel + queued worker must not both refund, and the job must not run."""
    from app.models import BulkJob, Verification

    headers = _user(client, "race@example.com", credits=100)
    monkeypatch.setattr(bulk, "submit_job", lambda job_id: None)
    res = client.post(
        "/api/v1/bulk",
        headers=headers,
        files={"file": ("a.csv", b"email\na@acme-corp.com\nb@acme-corp.com\n", "text/csv")},
    )
    job_id = res.json()["job_id"]
    assert client.post(f"/api/v1/bulk/{job_id}/cancel", headers=headers).status_code == 200
    db = database.SessionLocal()
    try:
        uid = db.query(User).filter(User.email == "race@example.com").one().id
        after_cancel = get_balance(db, uid)
    finally:
        db.close()

    # The queued worker now picks the job up
    bulk._process_bulk_job(job_id)

    db = database.SessionLocal()
    try:
        job = db.query(BulkJob).filter(BulkJob.id == job_id).one()
        assert job.status == "cancelled"
        assert job.processed == 0
        assert db.query(Verification).filter(Verification.bulk_job_id == job_id).count() == 0
        assert get_balance(db, uid) == after_cancel  # no second refund
    finally:
        db.close()
    # Cancelling twice is refused, not refunded again
    assert client.post(f"/api/v1/bulk/{job_id}/cancel", headers=headers).status_code == 400


def test_stats_aggregates_counts_and_daily_activity(client):
    from datetime import datetime, timezone

    headers = _user(client, "stats@example.com", credits=100)
    for bad in ("not-an-email", "also-bad", "still bad"):
        assert client.post("/api/v1/verify", headers=headers, json={"email": bad}).status_code == 200
    stats = client.get("/api/v1/stats", headers=headers).json()
    assert stats["total_verified"] == 3
    assert stats["invalid_count"] == 3
    assert stats["invalid_percent"] == 100.0
    assert len(stats["activity"]) == 14
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    assert stats["activity"][-1]["date"] == today
    assert stats["activity"][-1]["invalid"] == 3
    assert stats["activity"][-1]["total"] == 3
    assert sum(d["total"] for d in stats["activity"]) == 3


def test_rejects_unsupported_file_type(client):
    headers = _user(client, "badtype@example.com")
    res = client.post(
        "/api/v1/bulk", headers=headers, files={"file": ("a.pdf", b"%PDF", "application/pdf")}
    )
    assert res.status_code == 400


# --- Production features -----------------------------------------------------


def test_api_key_lifecycle(client):
    headers = _user(client, "keys@example.com")
    created = client.post("/api/v1/account/api-keys", headers=headers, json={"name": "CRM"})
    assert created.status_code == 201
    key = created.json()["key"]
    assert key.startswith("vm_live_")

    res = client.post("/api/v1/verify", headers={"X-API-Key": key}, json={"email": "a@acme-corp.com"})
    assert res.status_code == 200, res.text
    res = client.post(
        "/api/v1/verify", headers={"Authorization": f"Bearer {key}"}, json={"email": "b@acme-corp.com"}
    )
    assert res.status_code == 200

    # A key cannot mint more keys
    assert client.post("/api/v1/account/api-keys", headers={"X-API-Key": key}, json={}).status_code == 403

    listed = client.get("/api/v1/account/api-keys", headers=headers).json()
    assert listed[0]["name"] == "CRM" and "key" not in listed[0]
    assert client.delete(f"/api/v1/account/api-keys/{listed[0]['id']}", headers=headers).status_code == 204
    res = client.post("/api/v1/verify", headers={"X-API-Key": key}, json={"email": "a@acme-corp.com"})
    assert res.status_code == 401


def test_allow_block_list_applies_to_single_and_bulk(client):
    headers = _user(client, "lists@example.com")
    assert client.post(
        "/api/v1/account/rules", headers=headers, json={"value": "@blocked-co.com", "kind": "block"}
    ).status_code == 201
    assert client.post(
        "/api/v1/account/rules", headers=headers, json={"value": "not an email", "kind": "block"}
    ).status_code == 400
    single = client.post("/api/v1/verify", headers=headers, json={"email": "ceo@blocked-co.com"}).json()
    assert single["status"] == "invalid" and single["sub_status"] == "blocked_by_your_list"

    res = client.post(
        "/api/v1/bulk",
        headers=headers,
        files={"file": ("a.csv", b"email\nx@blocked-co.com\ny@acme-corp.com\n", "text/csv")},
    )
    job = _wait(client, headers, res.json()["job_id"])
    assert job["invalid_count"] == 1 and job["valid_count"] == 1
    rules = client.get("/api/v1/account/rules", headers=headers).json()
    assert rules[0]["value"] == "blocked-co.com" and rules[0]["target"] == "domain"
    assert client.delete(f"/api/v1/account/rules/{rules[0]['id']}", headers=headers).status_code == 204


def test_batch_verify_endpoint(client):
    headers = _user(client, "batch@example.com")
    res = client.post(
        "/api/v1/verify/batch",
        headers=headers,
        json={"emails": ["a@acme-corp.com", "A@acme-corp.com", "bad", "x@mailinator.com"]},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["total"] == 3
    assert body["counts"] == {"valid": 1, "invalid": 1, "risky": 1, "unknown": 0}
    assert body["results"][0]["email"] == "a@acme-corp.com"
    too_many = client.post(
        "/api/v1/verify/batch", headers=headers, json={"emails": [f"u{i}@x.com" for i in range(201)]}
    )
    assert too_many.status_code == 400


def test_zip_download_and_delete_job(client):
    import zipfile

    headers = _user(client, "zipdel@example.com")
    res = client.post("/api/v1/bulk", headers=headers, files={"file": ("my list.csv", CSV.encode(), "text/csv")})
    job_id = res.json()["job_id"]
    _wait(client, headers, job_id)
    z = client.get(f"/api/v1/bulk/{job_id}/download?format=zip", headers=headers)
    assert z.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert "my_list_all_results.csv" in names and "my_list_valid.csv" in names

    assert client.delete(f"/api/v1/bulk/{job_id}", headers=headers).status_code == 204
    assert client.get(f"/api/v1/bulk/{job_id}", headers=headers).status_code == 404
    assert not list((bulk.RESULTS_DIR).rglob(f"{job_id}*"))
    assert not list((bulk.UPLOAD_DIR).rglob(f"{job_id}*"))


def test_callback_url_rejects_private_addresses(client):
    headers = _user(client, "cbpriv@example.com")
    for url in ("http://127.0.0.1/hook", "http://169.254.169.254/latest", "ftp://example.com/x"):
        res = client.post(
            "/api/v1/bulk",
            headers=headers,
            data={"callback_url": url},
            files={"file": ("a.csv", b"email\na@acme-corp.com\n", "text/csv")},
        )
        assert res.status_code == 400, url


def test_job_webhook_is_delivered_and_signed(client, monkeypatch):
    import hashlib
    import hmac
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from app.services import outbound_webhooks

    received = {}
    done = threading.Event()

    class Hook(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            body = self.rfile.read(int(self.headers["Content-Length"]))
            received["body"] = body
            received["sig"] = self.headers["X-ValiMail-Signature"]
            self.send_response(200)
            self.end_headers()
            done.set()

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), Hook)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(outbound_webhooks, "_is_public_ip", lambda ip: True)
    try:
        headers = _user(client, "cbok@example.com")
        res = client.post(
            "/api/v1/bulk",
            headers=headers,
            data={"callback_url": f"http://127.0.0.1:{server.server_port}/hook"},
            files={"file": ("a.csv", b"email\na@acme-corp.com\n", "text/csv")},
        )
        assert res.status_code == 200, res.text
        assert done.wait(15)
        payload = json.loads(received["body"])
        assert payload["event"] == "bulk.completed" and payload["valid"] == 1
        secret = (get_settings().webhook_signing_secret or get_settings().jwt_secret).encode()
        expected = "sha256=" + hmac.new(secret, received["body"], hashlib.sha256).hexdigest()
        assert received["sig"] == expected
    finally:
        server.shutdown()


def test_retention_purges_old_jobs(client):
    from datetime import datetime, timedelta, timezone

    from app.models import BulkJob
    from app.services import retention

    headers = _user(client, "retention@example.com")
    res = client.post("/api/v1/bulk", headers=headers, files={"file": ("a.csv", b"email\na@acme-corp.com\n", "text/csv")})
    job_id = res.json()["job_id"]
    _wait(client, headers, job_id)
    db = database.SessionLocal()
    try:
        job = db.query(BulkJob).filter(BulkJob.id == job_id).one()
        job.created_at = datetime.now(timezone.utc) - timedelta(days=40)
        db.commit()
    finally:
        db.close()
    import app.services.retention as r

    r.UPLOAD_DIR, r.RESULTS_DIR = bulk.UPLOAD_DIR, bulk.RESULTS_DIR
    out = retention.purge_expired()
    assert out["jobs"] >= 1
    assert client.get(f"/api/v1/bulk/{job_id}", headers=headers).status_code == 404
    assert not list(bulk.RESULTS_DIR.rglob(f"{job_id}*"))


def test_customers_keep_their_data_for_2_days_and_the_admin_for_7(client, monkeypatch):
    from datetime import datetime, timedelta, timezone

    import app.services.retention as r
    from app.models import BulkJob, Verification

    monkeypatch.setattr(r, "UPLOAD_DIR", bulk.UPLOAD_DIR)
    monkeypatch.setattr(r, "RESULTS_DIR", bulk.RESULTS_DIR)
    monkeypatch.setenv("PRIVACY_ADMIN_CAN_VIEW_ALL", "true")
    get_settings.cache_clear()
    headers = _user(client, "twodays@example.com")
    res = client.post(
        "/api/v1/bulk", headers=headers, files={"file": ("mine.csv", b"email\na@acme-corp.com\n", "text/csv")}
    )
    job_id = res.json()["job_id"]
    done = _wait(client, headers, job_id)
    kept = datetime.fromisoformat(done["expires_at"]) - datetime.fromisoformat(done["created_at"])
    assert kept == timedelta(days=2)

    def age(**kwargs):
        db = database.SessionLocal()
        try:
            when = datetime.now(timezone.utc) - timedelta(**kwargs)
            db.query(BulkJob).filter(BulkJob.id == job_id).update({"created_at": when})
            db.query(Verification).filter(Verification.bulk_job_id == job_id).update({"created_at": when})
            db.commit()
        finally:
            db.close()
        assert r.purge_expired() is not None

    def customer():
        listed = any(j["job_id"] == job_id for j in client.get("/api/v1/bulk", headers=headers).json())
        codes = {
            client.get(f"/api/v1/bulk/{job_id}{path}", headers=headers).status_code
            for path in ("", "/preview", "/download", "/download?format=xlsx")
        }
        stats = client.get("/api/v1/stats", headers=headers).json()
        found = (
            client.get("/api/v1/history", headers=headers).json()["total"],
            client.get("/api/v1/history?search=a@acme-corp.com", headers=headers).json()["total"],
            len(stats["recent"]),
        )
        return listed, codes, found, stats["total_verified"]

    login = client.post(
        "/api/v1/auth/login",
        json={"email": get_settings().seed_admin_email, "password": get_settings().seed_admin_password},
    )
    admin = {"Authorization": f"Bearer {login.json()['access_token']}"}

    def admin_sees():
        items = client.get("/api/v1/admin/uploads?page_size=100", headers=admin).json()["items"]
        item = next((i for i in items if i["job_id"] == job_id), None)
        results = client.get(f"/api/v1/admin/uploads/{job_id}/download", headers=admin)
        original = client.get(f"/api/v1/admin/uploads/{job_id}/download?file=original", headers=admin)
        return item, results, original

    # Only the admin may use the admin download
    assert client.get("/api/v1/admin/uploads", headers=headers).status_code == 403
    assert client.get(f"/api/v1/admin/uploads/{job_id}/download", headers=headers).status_code == 403

    for hours in (0, 47):
        age(hours=hours)
        assert customer() == (True, {200}, (1, 1, 1), 1), hours
        assert admin_sees()[0]["user_email"] == "twodays@example.com"

    # After 2 days it is gone for the customer, not for the admin
    for hours in (49, 7 * 24 - 1):
        age(hours=hours)
        assert customer() == (False, {404}, (0, 0, 0), 1), hours
        assert client.delete(f"/api/v1/bulk/{job_id}", headers=headers).status_code == 404
        item, results, original = admin_sees()
        assert item["filename"] == "mine.csv" and item["results_ready"] is True
        assert b"a@acme-corp.com" in results.content
        assert original.content == b"email\na@acme-corp.com\n"

    # The switch takes the admin's access away
    monkeypatch.setenv("PRIVACY_ADMIN_CAN_VIEW_ALL", "false")
    get_settings.cache_clear()
    assert client.get("/api/v1/admin/uploads", headers=admin).status_code == 403
    assert client.get(f"/api/v1/admin/uploads/{job_id}/download", headers=admin).status_code == 403
    monkeypatch.setenv("PRIVACY_ADMIN_CAN_VIEW_ALL", "true")
    get_settings.cache_clear()

    # After 7 days it is gone for everyone; only counts are left, for the charts
    age(days=7, minutes=1)
    assert customer() == (False, {404}, (0, 0, 0), 1)
    item, results, original = admin_sees()
    assert item is None and results.status_code == 404 and original.status_code == 404
    for folder in (bulk.UPLOAD_DIR, bulk.RESULTS_DIR):
        assert not list(folder.rglob(f"{job_id}*"))
    db = database.SessionLocal()
    try:
        row = db.query(Verification).filter(Verification.bulk_job_id == job_id).one()
        assert row.original_email == "" and row.status == "valid"
        assert (row.normalized_email, row.email_blind_index, row.reason, row.details) == (None,) * 4
        job = db.query(BulkJob).filter(BulkJob.id == job_id).one()
        assert job.filename == "" and job.result_filename is None and job.total == 1
    finally:
        db.close()

    # and the counts go after DATA_RETENTION_DAYS
    age(days=31)
    db = database.SessionLocal()
    try:
        assert not db.query(BulkJob).filter(BulkJob.id == job_id).count()
    finally:
        db.close()


def test_files_are_encrypted_on_disk_but_download_readable(client):
    import zipfile

    from openpyxl import load_workbook

    headers = _user(client, "encfiles@example.com")
    res = client.post("/api/v1/bulk", headers=headers, files={"file": ("a.csv", CSV.encode(), "text/csv")})
    job_id = res.json()["job_id"]
    _wait(client, headers, job_id)
    url = f"/api/v1/bulk/{job_id}"

    csv_res = client.get(f"{url}/download", headers=headers)
    assert "rahul@acme-corp.com" in csv_res.text
    assert csv_res.headers["content-disposition"] == 'attachment; filename="validated_a.csv"'
    assert "rahul@acme-corp.com" in client.get(f"{url}/download?status=valid", headers=headers).text
    assert client.get(f"{url}/preview", headers=headers).json()["total"] == 6
    xlsx = client.get(f"{url}/download?format=xlsx", headers=headers).content
    sheet = load_workbook(io.BytesIO(xlsx))["All results"]
    assert "rahul@acme-corp.com" in [row[0] for row in sheet.values]
    archive = zipfile.ZipFile(io.BytesIO(client.get(f"{url}/download?format=zip", headers=headers).content))
    assert archive.read("a_all_results.csv") == csv_res.content

    files = [p for p in (*bulk.UPLOAD_DIR.rglob("*"), *bulk.RESULTS_DIR.rglob("*")) if p.is_file()]
    assert {p.suffix for p in files} == {".csv", ".xlsx", ".zip"} and len(files) == 4
    for path in files:
        assert path.read_bytes().startswith(b"enc:v1:"), path


def test_files_saved_before_encryption_still_open(client):
    headers = _user(client, "oldfiles@example.com")
    res = client.post("/api/v1/bulk", headers=headers, files={"file": ("a.csv", CSV.encode(), "text/csv")})
    job_id = res.json()["job_id"]
    _wait(client, headers, job_id)
    url = f"/api/v1/bulk/{job_id}/download"
    content = client.get(url, headers=headers).content
    next(bulk.RESULTS_DIR.rglob(f"{job_id}.csv")).write_bytes(content)
    assert client.get(url, headers=headers).content == content

    upload = next(bulk.UPLOAD_DIR.rglob(f"{job_id}_*"))
    upload.write_bytes(CSV.encode())
    db = database.SessionLocal()
    try:
        assert len(bulk._load_job_emails(db.get(models.BulkJob, job_id))) == 6
    finally:
        db.close()
