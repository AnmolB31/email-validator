"""Parse uploaded lists (CSV / TXT / XLSX) into a list of email strings.

Real-world files are messy: Excel exports use ';' or tabs, headers are named
"Email Address" or "E-mail", some files have no header at all, and many are
not UTF-8. This parser handles all of those.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable

from fastapi import HTTPException

from app.config import get_settings

ACCEPTED_EXTENSIONS = (".csv", ".txt", ".xlsx")

_HEADER_NAMES = {
    "email",
    "emails",
    "emailaddress",
    "emailaddresses",
    "mail",
    "emailid",
    "mailid",
    "workemail",
    "businessemail",
    "contactemail",
}
_ANGLE_RE = re.compile(r"<\s*([^<>\s]+@[^<>\s]+)\s*>")


def _norm_header(value: object) -> str:
    return re.sub(r"[^a-z]", "", str(value or "").lower())


def _clean(value: object) -> str:
    text = str(value or "").strip().strip('"').strip("'").strip()
    if not text:
        return ""
    if text.lower().startswith("mailto:"):
        text = text[7:]
    m = _ANGLE_RE.search(text)
    if m:
        text = m.group(1)
    return text.strip()


def _pick_column(rows: list[list[object]]) -> tuple[int, bool]:
    """Return (column index, first_row_is_header)."""
    if not rows:
        raise HTTPException(status_code=400, detail="File contains no rows")
    first = rows[0]
    for i, cell in enumerate(first):
        if _norm_header(cell) in _HEADER_NAMES:
            return i, True
    # No known header: choose column with the most '@' values in a sample
    sample = rows[:200]
    width = max((len(r) for r in sample), default=0)
    best, best_hits = -1, 0
    for i in range(width):
        hits = sum(1 for r in sample if i < len(r) and "@" in str(r[i] or ""))
        if hits > best_hits:
            best, best_hits = i, hits
    if best < 0:
        raise HTTPException(
            status_code=400,
            detail="Could not find an email column. Add a header named 'email'.",
        )
    header_present = "@" not in str(first[best] if best < len(first) else "")
    return best, header_present


def _decode(content: bytes) -> str:
    if content[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return content.decode("utf-16")
        except UnicodeDecodeError:
            pass
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    try:
        return content.decode("cp1252")
    except UnicodeDecodeError:
        return content.decode("latin-1")


def _rows_from_text(text: str) -> list[list[object]]:
    sample = text[:20_000]
    delimiter = ","
    try:
        delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        if sample.count(";") > sample.count(","):
            delimiter = ";"
        elif "\t" in sample:
            delimiter = "\t"
    return [row for row in csv.reader(io.StringIO(text), delimiter=delimiter) if row]


def _rows_from_xlsx(content: bytes) -> list[list[object]]:
    try:
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="Could not read the Excel file") from exc
    try:
        ws = wb.worksheets[0]
        rows: list[list[object]] = []
        for row in ws.iter_rows(values_only=True):
            if row and any(v not in (None, "") for v in row):
                rows.append(list(row))
        return rows
    finally:
        wb.close()


def parse_email_list(
    content: bytes, filename: str = "upload.csv", *, max_rows: int | None = None
) -> list[str]:
    settings = get_settings()
    max_rows = max_rows or settings.bulk_max_rows
    max_bytes = settings.bulk_max_file_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"File exceeds maximum size of {settings.bulk_max_file_mb} MB",
        )
    if not content.strip():
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    name = (filename or "").lower()
    if name.endswith(".xlsx") or content[:2] == b"PK":
        rows = _rows_from_xlsx(content)
    else:
        rows = _rows_from_text(_decode(content))

    col, has_header = _pick_column(rows)
    data: Iterable[list[object]] = rows[1:] if has_header else rows

    emails: list[str] = []
    for row in data:
        if col >= len(row):
            continue
        value = _clean(row[col])
        if value:
            emails.append(value)

    if not emails:
        raise HTTPException(status_code=400, detail="File contains no email addresses")
    if len(emails) > max_rows:
        detail = f"File exceeds maximum of {max_rows} rows"
        if max_rows < settings.bulk_max_rows:
            detail += " on the Free plan. Upgrade your plan or add credits for larger files"
        raise HTTPException(status_code=400, detail=detail)
    return emails


def dedupe(emails: list[str]) -> list[str]:
    """Case-insensitive de-duplication, first occurrence wins."""
    seen: set[str] = set()
    unique: list[str] = []
    for email in emails:
        key = email.strip().lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append(email.strip())
    return unique
