"""Where an IP address is: "Mumbai, Maharashtra, India".

Looked up on this server in the free DB-IP "IP to City Lite" database
(https://db-ip.com, CC BY 4.0), so no IP address is sent to anyone. The file is
downloaded on first start and refreshed every month by a background thread.
"""

from __future__ import annotations

import gzip
import ipaddress
import logging
import shutil
import threading
import time
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import httpx
import maxminddb

from app.config import GEOIP_DIR, get_settings

logger = logging.getLogger(__name__)

DB_FILE = GEOIP_DIR / "dbip-city-lite.mmdb"
DOWNLOAD_URL = "https://download.db-ip.com/free/dbip-city-lite-{month}.mmdb.gz"
REFRESH_AFTER_DAYS = 35
LOCAL = "Local network"

_reader: maxminddb.Reader | None = None
_reader_mtime = 0.0
_lock = threading.Lock()
_stop = threading.Event()
_thread: threading.Thread | None = None


def _open_reader() -> maxminddb.Reader | None:
    """The database, reopened after a refresh; None while it isn't downloaded yet."""
    global _reader, _reader_mtime
    try:
        mtime = DB_FILE.stat().st_mtime
    except FileNotFoundError:
        return None
    with _lock:
        if _reader is None or mtime != _reader_mtime:
            try:
                new_reader = maxminddb.open_database(str(DB_FILE))
            except (OSError, maxminddb.InvalidDatabaseError) as exc:
                logger.warning("GeoIP database unreadable: %s", exc)
                return None
            if _reader is not None:
                _reader.close()
            _reader, _reader_mtime = new_reader, mtime
            _cached_location.cache_clear()
        return _reader


def _name(part: dict | None) -> str | None:
    return ((part or {}).get("names") or {}).get("en")


@lru_cache(maxsize=4096)
def _cached_location(ip: str) -> str | None:
    reader = _reader
    if reader is None:
        return None
    try:
        record = reader.get(ip)
    except ValueError:
        return None
    if not isinstance(record, dict):
        return None
    subdivisions = record.get("subdivisions") or [None]
    parts = [_name(record.get("city")), _name(subdivisions[0]), _name(record.get("country"))]
    # Skip empty parts and a region that repeats the city (e.g. "Singapore, Singapore")
    out: list[str] = []
    for part in parts:
        if part and part not in out:
            out.append(part)
    return ", ".join(out) or None


def locate(ip: str | None) -> str | None:
    """City, region and country of an IP address; "Local network" for private ones."""
    if not ip or not get_settings().geoip_enabled:
        return None
    try:
        addr = ipaddress.ip_address(ip.strip("[]"))
    except ValueError:
        return None
    if not addr.is_global:
        return LOCAL
    if _open_reader() is None:
        return None
    return _cached_location(str(addr))


def _is_stale() -> bool:
    try:
        age = time.time() - DB_FILE.stat().st_mtime
    except FileNotFoundError:
        return True
    return age > REFRESH_AFTER_DAYS * 86400


def download_database() -> bool:
    """Fetch this month's file (or last month's, early in a month). True on success."""
    GEOIP_DIR.mkdir(parents=True, exist_ok=True)
    today = datetime.now(timezone.utc)
    months = [today.strftime("%Y-%m"), (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")]
    tmp_gz, tmp_db = DB_FILE.with_suffix(".mmdb.gz.part"), DB_FILE.with_suffix(".mmdb.part")
    for month in months:
        url = DOWNLOAD_URL.format(month=month)
        try:
            with httpx.stream("GET", url, timeout=120, follow_redirects=True) as res:
                if res.status_code == 404:
                    continue
                res.raise_for_status()
                with tmp_gz.open("wb") as fh:
                    for chunk in res.iter_bytes():
                        fh.write(chunk)
            with gzip.open(tmp_gz, "rb") as src, tmp_db.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            maxminddb.open_database(str(tmp_db)).close()  # refuse a broken file
            tmp_db.replace(DB_FILE)
            logger.info("GeoIP database updated (DB-IP City Lite %s)", month)
            return True
        except Exception as exc:  # network, disk or a corrupt file: keep the old database
            logger.warning("GeoIP download from %s failed: %s", url, exc)
            break
        finally:
            tmp_gz.unlink(missing_ok=True)
            tmp_db.unlink(missing_ok=True)
    return False


def _loop() -> None:
    while not _stop.is_set():
        if _is_stale():
            download_database()
        _stop.wait(24 * 3600)  # check once a day


def start_geoip_worker() -> None:
    global _thread
    if not get_settings().geoip_enabled or (_thread and _thread.is_alive()):
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="geoip", daemon=True)
    _thread.start()


def stop_geoip_worker() -> None:
    _stop.set()
