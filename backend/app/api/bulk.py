"""Bulk verification API.

Jobs run in a small in-process worker pool (BULK_MAX_CONCURRENT_JOBS). Uploads
are stored on disk, so jobs interrupted by a restart/deploy are picked up again
automatically at startup (see ``resume_interrupted_jobs``).
"""

from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.config import RESULTS_DIR, UPLOAD_DIR, get_settings
from app.database import SessionLocal, get_db
from app.deps import require_end_user, require_service
from app.models import BulkJob, User, Verification
from app.schemas import (
    BulkJobCreateResponse,
    BulkJobStatusResponse,
    BulkPreviewResponse,
)
from app.services import delivery_history
from app.services.address_rules import load_rules
from app.services.bulk_engine import BulkEngine
from app.services.bulk_input import ACCEPTED_EXTENSIONS, dedupe, parse_email_list
from app.services.bulk_results import (
    STATUSES,
    iter_csv_rows,
    iter_filtered_csv_text,
    result_to_row,
    write_csv,
    write_xlsx,
    write_zip,
)
from app.services.credits import bulk_row_limit, cost_for, credit, debit, refund_unknown
from app.services.outbound_webhooks import (
    CallbackUrlError,
    send_job_webhook,
    validate_callback_url,
)
from app.services.persistence import add_verifications
from app.services.privacy import read_encrypted_file, write_encrypted_file
from app.services.retention import delete_job_files
from app.services.tenancy import assert_owner_or_admin, customer_data_since

logger = logging.getLogger("vali-mail.bulk")

router = APIRouter(prefix="/api/v1", tags=["bulk"])

SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
BULK_PERSIST_BATCH_SIZE = 500
PROGRESS_COMMIT_SECONDS = 1.5

_job_executor: ThreadPoolExecutor | None = None
_executor_lock = threading.Lock()
# Process-local runtime info for status/ETA (jobs run in this process).
_runtime: dict[str, dict] = {}
_runtime_lock = threading.Lock()


def _executor() -> ThreadPoolExecutor:
    global _job_executor
    with _executor_lock:
        if _job_executor is None:
            _job_executor = ThreadPoolExecutor(
                max_workers=max(1, get_settings().bulk_max_concurrent_jobs),
                thread_name_prefix="bulk-job",
            )
        return _job_executor


def submit_job(job_id: str) -> None:
    with _runtime_lock:
        _runtime[job_id] = {"phase": "queued", "queued_at": time.monotonic()}
    _executor().submit(_run_job_safely, job_id)


def _run_job_safely(job_id: str) -> None:
    try:
        _process_bulk_job(job_id)
    except Exception:  # noqa: BLE001
        logger.exception("Bulk job %s crashed", job_id)


# ---------------------------------------------------------------------------
# Input helpers
# ---------------------------------------------------------------------------


def _sanitize_filename(name: str) -> str:
    base = Path(name or "upload.csv").name
    cleaned = SAFE_FILENAME_RE.sub("_", base).strip("._")
    if not cleaned.lower().endswith(ACCEPTED_EXTENSIONS):
        cleaned = f"{cleaned or 'upload'}.csv"
    return cleaned[:200]


def _parse_emails_from_csv(content: bytes, filename: str = "upload.csv") -> list[str]:
    """Backward-compatible wrapper (CSV, TXT and XLSX supported)."""
    return parse_email_list(content, filename)


def _owner_segment(job: BulkJob) -> str:
    return f"user_{job.user_id}" if job.user_id is not None else "shared"


def _upload_path(job: BulkJob) -> Path:
    return UPLOAD_DIR / _owner_segment(job) / f"{job.id}_{job.filename}"


def _load_job_emails(job: BulkJob) -> list[str]:
    path = _upload_path(job)
    if not path.exists():
        raise FileNotFoundError(str(path))
    return dedupe(parse_email_list(read_encrypted_file(path), job.filename))


# ---------------------------------------------------------------------------
# Worker
# ---------------------------------------------------------------------------


def _job_status(db: Session, job_id: str) -> str | None:
    row = db.query(BulkJob.status).filter(BulkJob.id == job_id).first()
    return row[0] if row else None


def _process_bulk_job(job_id: str, emails: list[str] | None = None) -> None:
    db = SessionLocal()
    started = time.monotonic()
    engine: BulkEngine | None = None
    try:
        job = db.query(BulkJob).filter(BulkJob.id == job_id).first()
        if not job or job.status in {"completed", "failed", "cancelled"}:
            return

        if emails is None:
            emails = _load_job_emails(job)

        # Atomic pending → running. If a cancel won the race the row is no
        # longer pending and the job must not run (it was already refunded).
        started_rows = (
            db.query(BulkJob)
            .filter(BulkJob.id == job_id, BulkJob.status == "pending")
            .update(
                {BulkJob.status: "running", BulkJob.total: len(emails)},
                synchronize_session=False,
            )
        )
        db.commit()
        if started_rows != 1:
            return
        db.refresh(job)

        owner_segment = _owner_segment(job)
        result_dir = RESULTS_DIR / owner_segment
        result_dir.mkdir(parents=True, exist_ok=True)
        result_path = result_dir / f"{job_id}.csv"

        cancel_flag = threading.Event()
        engine = BulkEngine(
            should_stop=cancel_flag.is_set,
            started_at=started,
            rules=load_rules(db, job.user_id),
            history=delivery_history.load(db, job.user_id, emails),
        )
        with _runtime_lock:
            _runtime[job_id] = {"started": started, "engine": engine}

        rows: list[dict | None] = [None] * len(emails)
        unpersisted: list = []
        counts = {"valid": 0, "invalid": 0, "risky": 0, "unknown": 0}
        processed = 0
        last_commit = time.monotonic()

        def flush(force: bool = False) -> None:
            nonlocal unpersisted, last_commit
            if not unpersisted:
                return
            if not force and len(unpersisted) < BULK_PERSIST_BATCH_SIZE and (
                time.monotonic() - last_commit < PROGRESS_COMMIT_SECONDS
            ):
                return
            add_verifications(
                db, unpersisted, bulk_job_id=job_id, user_id=job.user_id, compact=True
            )
            job.processed = processed
            job.valid_count = counts["valid"]
            job.invalid_count = counts["invalid"]
            job.risky_count = counts["risky"]
            job.unknown_count = counts["unknown"]
            db.commit()
            unpersisted = []
            last_commit = time.monotonic()
            if _job_status(db, job_id) == "cancelled":
                cancel_flag.set()

        for batch in engine.run(emails):
            for idx, result in batch:
                rows[idx] = result_to_row(result)
                counts[result.status if result.status in counts else "unknown"] += 1
                processed += 1
                unpersisted.append(result)
            flush()
            if cancel_flag.is_set():
                break
        flush(force=True)

        cancelled = cancel_flag.is_set() or _job_status(db, job_id) == "cancelled"
        with _runtime_lock:
            if job_id in _runtime:
                _runtime[job_id]["phase_override"] = "writing"

        write_csv(result_path, (row for row in rows if row is not None))
        if get_settings().bulk_generate_xlsx:
            try:
                write_xlsx(
                    result_path.with_suffix(".xlsx"),
                    result_path,
                    title=f"Vali-Mail results — {job.filename}",
                )
            except Exception:  # noqa: BLE001
                logger.exception("XLSX generation failed for job %s", job_id)

        db.refresh(job)
        job.status = "cancelled" if cancelled else "completed"
        job.result_filename = f"{owner_segment}/{job_id}.csv"
        job.completed_at = datetime.now(timezone.utc)
        db.commit()

        if job.callback_url:
            send_job_webhook(job.callback_url, _webhook_payload(job))

        stats = engine.stats
        logger.info(
            "Bulk job %s %s: %s rows in %.1fs (%.1f rows/s) domains=%s smtp_domains=%s "
            "sessions=%s connections=%s rcpts=%s port25_blocked=%s budget_hit=%s",
            job_id,
            job.status,
            processed,
            time.monotonic() - started,
            processed / max(0.001, time.monotonic() - started),
            stats.unique_domains,
            stats.smtp_domains,
            stats.smtp_sessions,
            stats.smtp_connections,
            stats.smtp_rcpts,
            stats.smtp_port_blocked,
            stats.smtp_budget_exhausted,
        )

        # Fair billing: refund unknown rows, plus rows never processed (cancel)
        if job.user_id is not None:
            owner = db.query(User).filter(User.id == job.user_id).first()
            if owner:
                unit = cost_for("bulk_row")
                if job.unknown_count > 0:
                    refund_unknown(
                        db,
                        owner,
                        unit * job.unknown_count,
                        reason=f"Refund: {job.unknown_count} unknown bulk row(s)",
                        ref_id=job_id,
                    )
                unprocessed = max(0, job.total - job.processed)
                if cancelled and unprocessed and unit > 0:
                    credit(
                        db,
                        owner,
                        unit * unprocessed,
                        reason=f"Refund: {unprocessed} bulk row(s) not processed (cancelled)",
                        service_key="refund_cancelled",
                        ref_id=job_id,
                    )
    except Exception as exc:  # noqa: BLE001
        logger.exception("Bulk job %s failed: %s", job_id, type(exc).__name__)
        try:
            db.rollback()
            job = db.query(BulkJob).filter(BulkJob.id == job_id).first()
            if job:
                job.status = "failed"
                job.error_message = "Bulk verification failed unexpectedly"
                job.completed_at = datetime.now(timezone.utc)
                db.commit()
                if job.callback_url:
                    send_job_webhook(job.callback_url, _webhook_payload(job))
                unprocessed = max(0, job.total - job.processed)
                owner = (
                    db.query(User).filter(User.id == job.user_id).first()
                    if job.user_id is not None
                    else None
                )
                if owner and unprocessed and cost_for("bulk_row") > 0:
                    credit(
                        db,
                        owner,
                        cost_for("bulk_row") * unprocessed,
                        reason=f"Refund: {unprocessed} bulk row(s) not processed (job failed)",
                        service_key="refund_failed",
                        ref_id=job_id,
                    )
        except Exception:  # noqa: BLE001
            logger.exception("Could not mark bulk job %s as failed", job_id)
    finally:
        with _runtime_lock:
            info = _runtime.get(job_id)
            if info is not None:
                info["finished"] = time.monotonic()
                info.pop("engine", None)
        db.close()


def _webhook_payload(job: BulkJob) -> dict:
    return {
        "event": f"bulk.{job.status}",
        "job_id": job.id,
        "filename": job.filename,
        "status": job.status,
        "total": job.total,
        "processed": job.processed,
        "valid": job.valid_count,
        "invalid": job.invalid_count,
        "risky": job.risky_count,
        "unknown": job.unknown_count,
        "completed_at": job.completed_at,
        "download_path": f"/api/v1/bulk/{job.id}/download",
    }


def resume_interrupted_jobs() -> int:
    """Re-queue jobs left pending/running by a restart. Returns count."""
    db = SessionLocal()
    resumed = 0
    try:
        jobs = (
            db.query(BulkJob)
            .filter(BulkJob.status.in_(("pending", "running")))
            .order_by(BulkJob.created_at.asc())
            .all()
        )
        for job in jobs:
            if not _upload_path(job).exists():
                job.status = "failed"
                job.error_message = "Upload file missing after restart; please re-upload"
                job.completed_at = datetime.now(timezone.utc)
                db.commit()
                # Rows were charged at upload and none will be processed now
                owner = db.query(User).filter(User.id == job.user_id).first() if job.user_id else None
                amount = cost_for("bulk_row") * job.total
                if owner and amount > 0:
                    credit(
                        db,
                        owner,
                        amount,
                        reason=f"Refund: bulk job could not resume ({job.total} rows)",
                        service_key="refund_failed",
                        ref_id=job.id,
                    )
                continue
            db.query(Verification).filter(Verification.bulk_job_id == job.id).delete(
                synchronize_session=False
            )
            job.status = "pending"
            job.processed = 0
            job.valid_count = job.invalid_count = job.risky_count = job.unknown_count = 0
            db.commit()
            submit_job(job.id)
            resumed += 1
    except Exception:  # noqa: BLE001
        logger.exception("Could not resume interrupted bulk jobs")
    finally:
        db.close()
    if resumed:
        logger.info("Resumed %s interrupted bulk job(s)", resumed)
    return resumed


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------


def _not_expired():
    """A customer's list stays visible for USER_DATA_DAYS (and always while it is running)."""
    return or_(
        BulkJob.created_at >= customer_data_since(), BulkJob.status.in_(("pending", "running"))
    )


def _get_owned_job(db: Session, job_id: str, user: User) -> BulkJob:
    job = db.query(BulkJob).filter(BulkJob.id == job_id, _not_expired()).first()
    if not job or not assert_owner_or_admin(user, job.user_id):
        raise HTTPException(status_code=404, detail="Bulk job not found")
    return job


def _status_response(job: BulkJob) -> BulkJobStatusResponse:
    progress = round((job.processed / job.total) * 100, 1) if job.total else 0.0
    with _runtime_lock:
        info = dict(_runtime.get(job.id) or {})
    elapsed = rate = eta = None
    phase = job.status
    engine = info.get("engine")
    if job.status == "running" and info.get("started"):
        elapsed = round(time.monotonic() - info["started"], 1)
        if engine is not None:
            phase = engine.stats.phase
        if info.get("phase_override"):
            phase = info["phase_override"]
        if elapsed > 0 and job.processed:
            rate = round(job.processed / elapsed, 1)
            remaining = max(0, job.total - job.processed)
            # ETA from the recent rate (last ~30 s): the SMTP tail is slower
            # than the DNS phase, so the overall average is too optimistic.
            now = time.monotonic()
            with _runtime_lock:
                live = _runtime.get(job.id)
                samples = live.setdefault("samples", []) if live is not None else []
                samples.append((now, job.processed))
                while len(samples) > 2 and now - samples[0][0] > 30:
                    samples.pop(0)
                t_old, p_old = samples[0]
            recent = (job.processed - p_old) / (now - t_old) if now - t_old >= 4 else None
            use_rate = recent if recent else rate
            eta = round(remaining / use_rate) if use_rate and remaining else (0 if not remaining else None)
            if engine is not None:
                budget_left = (
                    engine.started_at
                    + get_settings().bulk_smtp_time_budget_seconds
                    - time.monotonic()
                )
                if budget_left > 0:
                    cap = round(budget_left + 30)
                    eta = cap if eta is None else min(eta, cap)
    elif info.get("started") and info.get("finished"):
        elapsed = round(info["finished"] - info["started"], 1)
        rate = round(job.processed / elapsed, 1) if elapsed else None
    if job.completed_at and job.created_at and elapsed is None:
        created = job.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        completed = job.completed_at
        if completed.tzinfo is None:
            completed = completed.replace(tzinfo=timezone.utc)
        elapsed = round((completed - created).total_seconds(), 1)

    xlsx_ready = False
    if job.result_filename:
        xlsx_ready = (RESULTS_DIR / job.result_filename).with_suffix(".xlsx").exists()

    return BulkJobStatusResponse(
        job_id=job.id,
        filename=job.filename,
        status=job.status,
        phase=phase,
        total=job.total,
        processed=job.processed,
        valid_count=job.valid_count,
        invalid_count=job.invalid_count,
        risky_count=job.risky_count,
        unknown_count=job.unknown_count,
        progress_percent=progress,
        error_message=job.error_message,
        created_at=job.created_at,
        completed_at=job.completed_at,
        expires_at=job.created_at + timedelta(days=get_settings().user_data_days),
        elapsed_seconds=elapsed,
        rows_per_second=rate,
        eta_seconds=eta,
        download_ready=job.status in {"completed", "cancelled"} and bool(job.result_filename),
        xlsx_ready=xlsx_ready,
        callback_url=job.callback_url,
    )


@router.post("/bulk", response_model=BulkJobCreateResponse)
async def create_bulk_job(
    file: UploadFile = File(...),
    callback_url: str | None = Form(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(require_service("bulk")),
) -> BulkJobCreateResponse:
    if not file.filename or not file.filename.lower().endswith(ACCEPTED_EXTENSIONS):
        raise HTTPException(
            status_code=400, detail="Only CSV, TXT or XLSX files are accepted"
        )

    if callback_url:
        try:
            callback_url = validate_callback_url(callback_url)
        except CallbackUrlError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    max_bytes = get_settings().bulk_max_file_mb * 1024 * 1024
    content = await file.read(max_bytes + 1)
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    emails = parse_email_list(content, file.filename, max_rows=bulk_row_limit(db, user))
    unique_emails = dedupe(emails)
    duplicates_removed = len(emails) - len(unique_emails)

    job_id = str(uuid.uuid4())
    # Hard-stop: charge all unique rows up front before queueing work
    bulk_cost = cost_for("bulk_row") * len(unique_emails)
    debit(
        db,
        user,
        bulk_cost,
        service_key="bulk",
        reason=f"Bulk verify {len(unique_emails)} email(s)",
        ref_id=job_id,
    )

    safe_name = _sanitize_filename(file.filename)
    job = BulkJob(
        id=job_id,
        user_id=user.id,
        filename=safe_name,
        total=len(unique_emails),
        processed=0,
        status="pending",
        callback_url=callback_url or None,
    )
    upload_path = _upload_path(job)
    try:
        upload_path.parent.mkdir(parents=True, exist_ok=True)
        write_encrypted_file(upload_path, content)
    except OSError as exc:
        if bulk_cost > 0:
            credit(
                db,
                user,
                bulk_cost,
                reason="Refund: upload could not be stored",
                service_key="refund_failed",
                ref_id=job_id,
            )
        raise HTTPException(status_code=500, detail="Could not store uploaded file") from exc

    db.add(job)
    db.commit()

    submit_job(job_id)

    return BulkJobCreateResponse(
        job_id=job_id,
        status="pending",
        total=len(unique_emails),
        unique_total=len(unique_emails),
        duplicates_removed=duplicates_removed,
        message=(
            f"Bulk job created with {len(unique_emails)} unique email(s)"
            + (f" ({duplicates_removed} duplicate(s) removed)" if duplicates_removed else "")
        ),
    )


@router.get("/bulk", response_model=list[BulkJobStatusResponse])
def list_bulk_jobs(
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(require_end_user),
) -> list[BulkJobStatusResponse]:
    jobs = (
        db.query(BulkJob)
        .filter(BulkJob.user_id == user.id, _not_expired())
        .order_by(BulkJob.created_at.desc())
        .limit(limit)
        .all()
    )
    return [_status_response(job) for job in jobs]


@router.get("/bulk/{job_id}", response_model=BulkJobStatusResponse)
def get_bulk_job(
    job_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_end_user),
) -> BulkJobStatusResponse:
    return _status_response(_get_owned_job(db, job_id, user))


@router.post("/bulk/{job_id}/cancel", response_model=BulkJobStatusResponse)
def cancel_bulk_job(
    job_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_end_user),
) -> BulkJobStatusResponse:
    job = _get_owned_job(db, job_id, user)
    if job.status not in {"pending", "running"}:
        raise HTTPException(status_code=400, detail=f"Job is already {job.status}")
    # Compare-and-set so the worker and this request never both refund:
    # pending → cancelled: refunded here, worker will not start it.
    # running → cancelled: the worker stops and refunds unprocessed rows.
    now = datetime.now(timezone.utc)
    was_pending = (
        db.query(BulkJob)
        .filter(BulkJob.id == job.id, BulkJob.status == "pending")
        .update(
            {BulkJob.status: "cancelled", BulkJob.completed_at: now},
            synchronize_session=False,
        )
        == 1
    )
    if not was_pending:
        changed = (
            db.query(BulkJob)
            .filter(BulkJob.id == job.id, BulkJob.status == "running")
            .update({BulkJob.status: "cancelled"}, synchronize_session=False)
        )
        if changed != 1:
            db.commit()
            db.refresh(job)
            raise HTTPException(status_code=400, detail=f"Job is already {job.status}")
    db.commit()
    db.refresh(job)
    if was_pending:
        # Never started: refund everything (completed_at already set above).
        owner = db.query(User).filter(User.id == job.user_id).first() if job.user_id else None
        amount = cost_for("bulk_row") * job.total
        if owner and amount > 0:
            credit(
                db,
                owner,
                amount,
                reason=f"Refund: bulk job cancelled before start ({job.total} rows)",
                service_key="refund_cancelled",
                ref_id=job.id,
            )
    db.refresh(job)
    return _status_response(job)


@router.delete("/bulk/{job_id}", status_code=204, response_class=Response, response_model=None)
def delete_bulk_job(
    job_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_end_user),
) -> Response:
    """Permanently delete a job, its uploaded list and its result files."""
    job = _get_owned_job(db, job_id, user)
    if job.status in {"pending", "running"}:
        raise HTTPException(status_code=400, detail="Cancel the job before deleting it")
    delete_job_files(job, UPLOAD_DIR, RESULTS_DIR)
    db.query(Verification).filter(Verification.bulk_job_id == job.id).delete(
        synchronize_session=False
    )
    db.delete(job)
    db.commit()
    with _runtime_lock:
        _runtime.pop(job_id, None)
    return Response(status_code=204)


def _result_path(job: BulkJob) -> Path:
    if job.status not in {"completed", "cancelled"} or not job.result_filename:
        raise HTTPException(status_code=400, detail="Results are not ready for download")
    rel = Path(job.result_filename)
    if rel.is_absolute() or ".." in rel.parts:
        raise HTTPException(status_code=404, detail="Result file not found")
    path = (RESULTS_DIR / rel).resolve()
    if not path.exists() or not path.is_relative_to(RESULTS_DIR.resolve()):
        raise HTTPException(status_code=404, detail="Result file not found")
    return path


def _file_response(path: Path, media_type: str, filename: str) -> Response:
    return Response(
        read_encrypted_file(path),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/bulk/{job_id}/download")
def download_bulk_results(
    job_id: str,
    format: Literal["csv", "xlsx", "zip"] = Query("csv"),
    status: Literal["all", "valid", "invalid", "risky", "unknown"] = Query("all"),
    db: Session = Depends(get_db),
    user: User = Depends(require_end_user),
):
    job = _get_owned_job(db, job_id, user)
    path = _result_path(job)
    stem = Path(job.filename).stem

    if format == "xlsx":
        xlsx_path = path.with_suffix(".xlsx")
        if not xlsx_path.exists():
            write_xlsx(xlsx_path, path, title=f"Vali-Mail results — {job.filename}")
        return _file_response(
            xlsx_path,
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            f"validated_{stem}.xlsx",
        )

    if format == "zip":
        zip_path = path.with_suffix(".zip")
        if not zip_path.exists():
            write_zip(zip_path, path, stem=stem)
        return _file_response(zip_path, "application/zip", f"validated_{stem}.zip")

    if status == "all":
        return _file_response(path, "text/csv", f"validated_{stem}.csv")

    return StreamingResponse(
        iter_filtered_csv_text(path, status),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{status}_{stem}.csv"'},
    )


@router.get("/bulk/{job_id}/preview", response_model=BulkPreviewResponse)
def preview_bulk_results(
    job_id: str,
    status: Literal["all", "valid", "invalid", "risky", "unknown"] = Query("all"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(require_end_user),
) -> BulkPreviewResponse:
    job = _get_owned_job(db, job_id, user)
    path = _result_path(job)
    rows = []
    matched = 0
    for row in iter_csv_rows(path, status):
        if matched >= offset and len(rows) < limit:
            rows.append(
                {
                    "email": row.get("email", ""),
                    "status": row.get("status", ""),
                    "confidence": row.get("confidence", ""),
                    "score": float(row.get("score") or 0),
                    "sub_status": row.get("sub_status", ""),
                    "reason": row.get("reason", ""),
                    "did_you_mean": row.get("did_you_mean", ""),
                }
            )
        matched += 1
    return BulkPreviewResponse(job_id=job.id, status=status, total=matched, rows=rows)


__all__ = ["router", "resume_interrupted_jobs", "submit_job", "STATUSES"]
