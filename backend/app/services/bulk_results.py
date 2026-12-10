"""Result files for bulk jobs: full CSV, per-status CSV and an Excel workbook."""

from __future__ import annotations

import csv
import io
from collections import Counter
from collections.abc import Iterable, Iterator
from datetime import datetime, timezone
from pathlib import Path

from app.services.privacy import read_encrypted_file, write_encrypted_file
from app.services.validator import ValidationResult

STATUSES = ("valid", "risky", "invalid", "unknown")

# Ordered for people reading the sheet: what matters first.
CSV_FIELDS = [
    "email",
    "status",
    "confidence",
    "score",
    "risk",
    "send_recommendation",
    "sub_status",
    "reason",
    "did_you_mean",
    "normalized_email",
    "syntax_valid",
    "domain_valid",
    "mx_valid",
    "disposable",
    "role_based",
    "free_email",
    "catch_all",
    "catch_all_score",
    "smtp_status",
    "smtp_confident",
    "smtp_detail",
    "mx_record",
    "smtp_provider",
    "verified_at",
]

STATUS_LABELS = {
    "valid": "Valid",
    "risky": "Risky",
    "invalid": "Invalid",
    "unknown": "Unknown",
}


def result_to_row(result: ValidationResult) -> dict[str, object]:
    smtp_detail = ""
    if isinstance(result.checks, dict):
        smtp_detail = (result.checks.get("smtp") or {}).get("reason") or ""
    return {
        "email": result.email,
        "status": result.status,
        "confidence": result.confidence,
        "score": result.score,
        "risk": result.risk,
        "send_recommendation": result.send_recommendation,
        "sub_status": result.sub_status or "",
        "reason": "; ".join(result.score_reasons) if result.score_reasons else "",
        "did_you_mean": result.did_you_mean or "",
        "normalized_email": result.normalized_email or "",
        "syntax_valid": result.syntax_valid,
        "domain_valid": result.domain_valid,
        "mx_valid": result.mx_valid,
        "disposable": result.disposable,
        "role_based": result.role_based,
        "free_email": result.free_email,
        "catch_all": "" if result.catch_all is None else result.catch_all,
        "catch_all_score": "" if result.catch_all_score is None else result.catch_all_score,
        "smtp_status": result.smtp_status,
        "smtp_confident": result.smtp_confident,
        "smtp_detail": smtp_detail,
        "mx_record": result.mx_record or "",
        "smtp_provider": result.smtp_provider or "",
        "verified_at": result.verified_at.isoformat(),
    }


def write_csv(path: Path, rows: Iterable[dict[str, object]]) -> int:
    count = 0
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
        count += 1
    write_encrypted_file(path, buf.getvalue().encode("utf-8"))
    return count


def iter_csv_rows(path: Path, status: str | None = None) -> Iterator[dict[str, str]]:
    text = read_encrypted_file(path).decode("utf-8")
    for row in csv.DictReader(io.StringIO(text, newline="")):
        if status and status != "all" and row.get("status") != status:
            continue
        yield row


def iter_filtered_csv_text(path: Path, status: str) -> Iterator[str]:
    """Stream a CSV containing only rows of one status (header included)."""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    yield buf.getvalue()
    buf.seek(0)
    buf.truncate()
    for i, row in enumerate(iter_csv_rows(path, status), 1):
        writer.writerow(row)
        if i % 500 == 0:
            yield buf.getvalue()
            buf.seek(0)
            buf.truncate()
    if buf.tell():
        yield buf.getvalue()


def write_xlsx(path: Path, csv_path: Path, *, title: str = "Vali-Mail results") -> None:
    """Excel workbook: Summary + All + one tab per status (write-only, low memory)."""
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Alignment, Font, PatternFill

    counts: Counter[str] = Counter(row.get("status", "") for row in iter_csv_rows(csv_path))
    confidence: Counter[tuple[str, str]] = Counter(
        (row.get("status", ""), row.get("confidence", "")) for row in iter_csv_rows(csv_path)
    )
    total = sum(counts.values())

    wb = Workbook(write_only=True)
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="1F2937")
    fills = {
        "valid": PatternFill("solid", fgColor="DCFCE7"),
        "risky": PatternFill("solid", fgColor="FEF3C7"),
        "invalid": PatternFill("solid", fgColor="FEE2E2"),
        "unknown": PatternFill("solid", fgColor="E5E7EB"),
    }

    # Summary --------------------------------------------------------------
    ws = wb.create_sheet("Summary")
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 14
    ws.column_dimensions["C"].width = 12

    def bold(ws_, value):
        c = WriteOnlyCell(ws_, value=value)
        c.font = Font(bold=True)
        return c

    ws.append([bold(ws, title)])
    ws.append(["Generated", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")])
    ws.append([])
    ws.append([bold(ws, "Status"), bold(ws, "Count"), bold(ws, "Share")])
    for status in STATUSES:
        n = counts.get(status, 0)
        label = WriteOnlyCell(ws, value=STATUS_LABELS[status])
        label.fill = fills[status]
        share = WriteOnlyCell(ws, value=(n / total) if total else 0)
        share.number_format = "0.0%"
        ws.append([label, n, share])
    ws.append([bold(ws, "Total"), bold(ws, total)])
    ws.append([])
    ws.append([bold(ws, "Valid — confidence breakdown")])
    ws.append(
        ["High (mailbox confirmed by mail server)", confidence.get(("valid", "high"), 0)]
    )
    ws.append(
        [
            "Medium (domain + MX verified; provider blocks mailbox probes)",
            confidence.get(("valid", "medium"), 0),
        ]
    )
    ws.append([])
    ws.append([bold(ws, "How to use")])
    for line in (
        "Valid: safe to send.",
        "Risky: disposable, role inbox (info@, support@), catch-all domain or likely typo.",
        "Invalid: do not send (bad syntax, domain/MX missing, or mailbox rejected).",
        "Unknown: mail server gave an ambiguous answer; re-verify later.",
    ):
        ws.append([line])

    # Data tabs -----------------------------------------------------------------
    widths = {
        "email": 36,
        "status": 10,
        "confidence": 11,
        "score": 7,
        "risk": 8,
        "send_recommendation": 18,
        "sub_status": 24,
        "reason": 70,
        "did_you_mean": 30,
        "normalized_email": 34,
        "smtp_detail": 60,
        "mx_record": 30,
        "verified_at": 30,
    }

    def data_sheet(name: str, status: str | None) -> None:
        sheet = wb.create_sheet(name)
        sheet.freeze_panes = "A2"
        for i, col in enumerate(CSV_FIELDS):
            letter = _col_letter(i)
            sheet.column_dimensions[letter].width = widths.get(col, 13)
        header = []
        for col in CSV_FIELDS:
            c = WriteOnlyCell(sheet, value=col)
            c.font = header_font
            c.fill = header_fill
            c.alignment = Alignment(vertical="center")
            header.append(c)
        sheet.append(header)
        for row in iter_csv_rows(csv_path, status):
            values: list[object] = []
            for col in CSV_FIELDS:
                v: object = row.get(col, "")
                if col == "score":
                    try:
                        v = float(v)  # type: ignore[arg-type]
                    except (TypeError, ValueError):
                        pass
                values.append(v)
            if status is None:
                cell = WriteOnlyCell(sheet, value=values[1])
                fill = fills.get(str(values[1]))
                if fill is not None:
                    cell.fill = fill
                values[1] = cell
            sheet.append(values)

    data_sheet("All results", None)
    for status in STATUSES:
        data_sheet(STATUS_LABELS[status], status)

    out = io.BytesIO()
    wb.save(out)
    write_encrypted_file(path, out.getvalue())


def _col_letter(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def write_zip(path: Path, csv_path: Path, *, stem: str) -> None:
    """ZIP with all_results.csv plus one CSV per status (ZeroBounce-style split)."""
    import zipfile

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{stem}_all_results.csv", read_encrypted_file(csv_path))
        for status in STATUSES:
            buf = io.StringIO()
            writer = csv.DictWriter(buf, fieldnames=CSV_FIELDS, extrasaction="ignore")
            writer.writeheader()
            for row in iter_csv_rows(csv_path, status):
                writer.writerow(row)
            zf.writestr(f"{stem}_{status}.csv", buf.getvalue())
    write_encrypted_file(path, out.getvalue())
