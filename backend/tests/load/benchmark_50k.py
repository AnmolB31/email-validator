"""End-to-end 50k-row benchmark through the real HTTP API.

Runs the FastAPI app under uvicorn, uploads a CSV, polls progress, downloads
CSV + XLSX, and prints a timing report. DNS and SMTP are simulated locally so
the run is reproducible without internet access:

  * DNS: 20–300 ms per lookup, ~3 % of domains time out on the first try
  * major providers (gmail/yahoo/outlook/...) have MX but are never probed
  * company domains: real SMTP dialogue with 80 ms per reply (internet RTT),
    ~70 % of mailboxes exist; one domain is a catch-all; one is a "tarpit"
    answering every command after 0.5 s
  * long-tail domains: ~50 % NXDOMAIN, ~20 % working SMTP, ~15 % MX that
    silently drops port 25 (full timeout), ~15 % connection refused

Scenario ``--port25-blocked`` simulates a cloud host where outbound port 25 is
firewalled (every MX black-holed).

Usage (from backend/):
    python -m tests.load.benchmark_50k path/to/emails.csv [--port25-blocked]
    python -m tests.load.benchmark_50k --serve-only --http-port 8000   # UI demo
"""

from __future__ import annotations

import argparse
import logging
import os
import random
import sys
import tempfile
import threading
import time
import zlib
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("csv", nargs="?")
ap.add_argument("--serve-only", action="store_true", help="just run the API with simulated DNS/SMTP")
ap.add_argument("--port25-blocked", action="store_true")
ap.add_argument("--http-port", type=int, default=8765)
args = ap.parse_args()

work = Path(tempfile.mkdtemp(prefix="valimail-bench-"))
from tests.fake_smtp import FakeSmtpServer, free_port  # noqa: E402

SMTP_PORT = free_port()
os.environ.update(
    {
        "DATABASE_URL": f"sqlite:///{(work / 'bench.db').as_posix()}",
        "STORAGE_DIR": str(work),
        "AUTO_CREATE_SCHEMA": "true",
        "SMTP_CHECK_ENABLED": "true",
        "SMTP_PORT": str(SMTP_PORT),
        "RATE_LIMIT_PER_MINUTE": "100000",
        "JWT_SECRET": "bench-secret",
        "DATA_ENCRYPTION_KEY": "bench-key",
    }
)

import httpx  # noqa: E402
import uvicorn  # noqa: E402

from app.services import dns_check  # noqa: E402
from app.services.disposable_check import is_disposable_domain  # noqa: E402
from app.services.dns_check import DnsResult  # noqa: E402
from app.services.enrichment import COMMON_DOMAIN_TYPOS  # noqa: E402
from app.services.provider_policy import MAJOR_MAILBOX_PROVIDERS  # noqa: E402

FAST_IP, TARPIT_IP = "127.0.0.1", "127.0.0.5"
BLACKHOLE_IP, REFUSED_IP = "127.0.2.1", "127.0.3.1"
COMPANY = {
    "pixelforge-studio.com",
    "greenleaf-traders.co.in",
    "harbor-finance.in",
    "zenith-logistics.in",
    "sunrise-pharma.co.in",
    "nexora-labs.com",
    "oakridge-consulting.com",
    "urbannest-realty.in",
    "novaedge-tech.com",
    "bluepeak-systems.com",
    "brightpath-solutions.in",
    "cloudkart-retail.com",
}
TARPIT = {"cloudkart-retail.com"}
CATCH_ALL = {"pixelforge-studio.com"}


def _bucket(domain: str) -> int:
    return zlib.crc32(domain.encode()) % 100


def classify(domain: str) -> tuple[str, str | None]:
    """-> (kind, mx_ip) kind: ok | nx | nomx"""
    if domain in MAJOR_MAILBOX_PROVIDERS or is_disposable_domain(domain):
        return "ok", FAST_IP
    if domain in TARPIT:
        return "ok", TARPIT_IP
    if domain in COMPANY or domain in COMMON_DOMAIN_TYPOS:
        return "ok", FAST_IP
    if domain in {"example.com", "example.org"}:
        return "nomx", None
    b = _bucket(domain)
    if b < 50:
        return "nx", None
    if b < 70:
        return "ok", FAST_IP
    if b < 85:
        return "ok", BLACKHOLE_IP  # port 25 silently dropped (full timeout)
    return "ok", REFUSED_IP  # nothing listening -> connection refused


_first_try: set[str] = set()
_lock = threading.Lock()


def fake_lookup(domain: str) -> DnsResult:
    time.sleep(random.uniform(0.02, 0.3))
    with _lock:
        first = domain not in _first_try
        _first_try.add(domain)
    if first and _bucket(domain[::-1]) < 3:
        time.sleep(3)
        return DnsResult(
            domain_ok=False,
            mx_ok=False,
            domain_reason="DNS lookup timed out",
            mx_reason="MX lookup timed out",
        )
    kind, ip = classify(domain)
    if kind == "nx":
        return DnsResult(
            domain_ok=False,
            mx_ok=False,
            domain_reason="Domain does not exist (NXDOMAIN)",
            mx_reason="No MX records because domain does not exist",
        )
    if kind == "nomx":
        return DnsResult(domain_ok=True, mx_ok=False, mx_reason="No usable MX hosts found")
    # Unique MX hostname per domain (like the real internet), mapped to a
    # simulated server by the patched socket layer below.
    return DnsResult(
        domain_ok=True, mx_ok=True, hosts=[{"host": f"mx.{domain}", "preference": 10}]
    )


dns_check._lookup_dns_mx = fake_lookup

import smtplib  # noqa: E402
import socket as _socket  # noqa: E402

_real_create_connection = _socket.create_connection


def _fake_create_connection(address, *a, **kw):
    host, port = address
    if isinstance(host, str) and host.startswith("mx."):
        _, ip = classify(host[3:])
        if args.port25_blocked:
            ip = BLACKHOLE_IP
        host = ip
    return _real_create_connection((host, port), *a, **kw)


smtplib.socket.create_connection = _fake_create_connection


def main() -> int:
    logging.getLogger("httpx").setLevel(logging.WARNING)
    csv_bytes = Path(args.csv).read_bytes() if args.csv else b""
    domains_conf = {d: {"exists_ratio": 0.7} for d in COMPANY}
    for d in CATCH_ALL:
        domains_conf[d] = {"catch_all": True}

    servers = []
    if not args.port25_blocked:
        servers.append(FakeSmtpServer(FAST_IP, SMTP_PORT, domains=domains_conf, latency=0.08))
        servers.append(FakeSmtpServer(TARPIT_IP, SMTP_PORT, domains=domains_conf, latency=0.5))
    servers.append(FakeSmtpServer(BLACKHOLE_IP, SMTP_PORT, blackhole=True, blackhole_hold=30))
    for s in servers:
        s.__enter__()

    from app.main import app

    config = uvicorn.Config(app, host="127.0.0.1", port=args.http_port, log_level="warning")
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    while not server.started:
        time.sleep(0.05)

    if args.serve_only:
        print(f"API with simulated DNS/SMTP on http://127.0.0.1:{args.http_port} (Ctrl+C to stop)")
        while True:
            time.sleep(3600)

    base = f"http://127.0.0.1:{args.http_port}"
    with httpx.Client(base_url=base, timeout=120) as http:
        reg = http.post(
            "/api/v1/auth/register",
            json={
                "email": "bench@vali-mail.dev",
                "username": "bench",
                "password": "Str0ng!Pass9",
                "full_name": "Bench",
            },
        )
        reg.raise_for_status()
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        from app.database import SessionLocal
        from app.models import User
        from app.services.credits import credit

        db = SessionLocal()
        user = db.query(User).filter(User.email == "bench@vali-mail.dev").one()
        credit(db, user, 100_000, reason="bench")
        db.close()

        t0 = time.monotonic()
        up = http.post(
            "/api/v1/bulk",
            headers=headers,
            files={"file": (Path(args.csv).name, csv_bytes, "text/csv")},
        )
        up.raise_for_status()
        job_id = up.json()["job_id"]
        print(f"uploaded: {up.json()['message']} (upload {time.monotonic() - t0:.1f}s)")

        last = None
        while True:
            job = http.get(f"/api/v1/bulk/{job_id}", headers=headers).json()
            line = (
                f"[{time.monotonic() - t0:6.1f}s] {job['status']:9} phase={job.get('phase')!s:8} "
                f"{job['processed']:>6}/{job['total']} ({job['progress_percent']:5.1f}%) "
                f"valid={job['valid_count']} invalid={job['invalid_count']} "
                f"risky={job['risky_count']} unknown={job['unknown_count']} "
                f"rate={job.get('rows_per_second')} eta={job.get('eta_seconds')}"
            )
            if line[10:] != (last or "")[10:]:
                print(line, flush=True)
                last = line
            if job["status"] in {"completed", "failed", "cancelled"}:
                break
            time.sleep(2)
        total_s = time.monotonic() - t0

        t1 = time.monotonic()
        csv_res = http.get(f"/api/v1/bulk/{job_id}/download", headers=headers)
        valid_res = http.get(f"/api/v1/bulk/{job_id}/download?status=valid", headers=headers)
        xlsx_res = http.get(f"/api/v1/bulk/{job_id}/download?format=xlsx", headers=headers)
        dl_s = time.monotonic() - t1
        out = work / "results"
        (work / "validated.csv").write_bytes(csv_res.content)
        (work / "valid_only.csv").write_bytes(valid_res.content)
        (work / "validated.xlsx").write_bytes(xlsx_res.content)

    print()
    print("=" * 70)
    print(f"Scenario         : {'port 25 blocked' if args.port25_blocked else 'mixed internet'}")
    print(f"Job status       : {job['status']}")
    print(f"Rows             : {job['processed']} / {job['total']}")
    print(f"Wall time        : {total_s:.1f}s ({total_s / 60:.2f} min)  target < 20 min")
    print(f"Throughput       : {job['processed'] / total_s:.1f} rows/s")
    print(
        f"Valid {job['valid_count']} | Invalid {job['invalid_count']} | "
        f"Risky {job['risky_count']} | Unknown {job['unknown_count']}"
    )
    print(f"CSV rows         : {len(csv_res.text.splitlines()) - 1}")
    print(f"Valid-only rows  : {len(valid_res.text.splitlines()) - 1}")
    print(f"XLSX size        : {len(xlsx_res.content) / 1e6:.1f} MB")
    print(f"Downloads took   : {dl_s:.1f}s")
    print(f"SMTP connections : {sum(s.connections for s in servers)}")
    print(f"SMTP RCPTs       : {sum(s.rcpts for s in servers)}")
    print(f"Artifacts in     : {work}")
    _ = out
    server.should_exit = True
    return 0 if job["status"] == "completed" and total_s < 1200 else 1


if __name__ == "__main__":
    sys.exit(main())
