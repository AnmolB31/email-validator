"""Automatic deletion of old uploads, result files, verification rows and deleted users' details."""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone

from app.config import RESULTS_DIR, UPLOAD_DIR, get_settings
from app.database import SessionLocal
from app.models import BulkJob, DeletedUser, DeliveryResult, Verification
from app.services.delivery_history import FRESH_DAYS

logger = logging.getLogger("vali-mail.retention")

_stop = threading.Event()
_thread: threading.Thread | None = None
RUN_EVERY_SECONDS = 3600


def delete_job_files(job: BulkJob, upload_dir=None, results_dir=None) -> None:
    upload_dir = upload_dir or UPLOAD_DIR
    results_dir = results_dir or RESULTS_DIR
    seg = f"user_{job.user_id}" if job.user_id is not None else "shared"
    # Globs also catch a half-written .tmp file left by a crash
    for path in (
        *(upload_dir / seg).glob(f"{job.id}_*"),
        *(results_dir / seg).glob(f"{job.id}.*"),
    ):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.warning("Could not delete %s", path)


def purge_expired(now: datetime | None = None) -> dict[str, int]:
    days = get_settings().data_retention_days
    if days <= 0:
        return {"jobs": 0, "verifications": 0}
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    db = SessionLocal()
    try:
        jobs = (
            db.query(BulkJob)
            .filter(
                BulkJob.created_at < cutoff,
                BulkJob.status.in_(("completed", "failed", "cancelled")),
            )
            .all()
        )
        for job in jobs:
            delete_job_files(job)
            db.query(Verification).filter(Verification.bulk_job_id == job.id).delete(
                synchronize_session=False
            )
            db.delete(job)
        removed = (
            db.query(Verification)
            .filter(Verification.created_at < cutoff)
            .delete(synchronize_session=False)
        )
        # Too old to say anything about the mailbox
        stale = (now or datetime.now(timezone.utc)) - timedelta(days=max(FRESH_DAYS.values()))
        db.query(DeliveryResult).filter(DeliveryResult.occurred_at < stale).delete(
            synchronize_session=False
        )
        # Deleted customers: keep the totals for analytics, not who they were
        db.query(DeletedUser).filter(
            DeletedUser.deleted_at < cutoff, DeletedUser.email != ""
        ).update(
            {"email": "", "username": "", "full_name": "", "reason": None},
            synchronize_session=False,
        )
        db.commit()
        if jobs or removed:
            logger.info(
                "Retention: removed %s bulk job(s) and %s verification row(s) older than %s days",
                len(jobs),
                removed,
                days,
            )
        return {"jobs": len(jobs), "verifications": int(removed or 0)}
    except Exception:  # noqa: BLE001
        db.rollback()
        logger.exception("Retention purge failed")
        return {"jobs": 0, "verifications": 0}
    finally:
        db.close()


def _loop() -> None:
    while not _stop.wait(5):
        purge_expired()
        if _stop.wait(RUN_EVERY_SECONDS):
            return


def start_retention_worker() -> None:
    global _thread
    if get_settings().data_retention_days <= 0 or (_thread and _thread.is_alive()):
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="retention", daemon=True)
    _thread.start()


def stop_retention_worker() -> None:
    _stop.set()


