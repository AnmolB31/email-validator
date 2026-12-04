import pytest
from fastapi import HTTPException

from app.api.bulk import _parse_emails_from_csv, _sanitize_filename


def test_parse_valid_csv():
    content = b"email\njohn@example.com\njane@example.org\n"
    emails = _parse_emails_from_csv(content)
    assert emails == ["john@example.com", "jane@example.org"]


def test_parse_csv_accepts_50000_rows():
    content = "email\n" + "".join(
        f"user{index}@example.com\n" for index in range(50_000)
    )
    assert len(_parse_emails_from_csv(content.encode())) == 50_000


def test_parse_csv_rejects_more_than_50000_rows():
    content = "email\n" + "".join(
        f"user{index}@example.com\n" for index in range(50_001)
    )
    with pytest.raises(HTTPException) as exc:
        _parse_emails_from_csv(content.encode())
    assert exc.value.status_code == 400
    assert "50000" in exc.value.detail


def test_malformed_csv_missing_email_column():
    content = b"name,phone\nAlice,123\n"
    with pytest.raises(HTTPException) as exc:
        _parse_emails_from_csv(content)
    assert exc.value.status_code == 400
    assert "email" in exc.value.detail.lower()


def test_empty_csv():
    content = b"email\n\n\n"
    with pytest.raises(HTTPException) as exc:
        _parse_emails_from_csv(content)
    assert exc.value.status_code == 400


def test_sanitize_filename_path_traversal():
    assert ".." not in _sanitize_filename("../../etc/passwd.csv")
    assert _sanitize_filename("report.csv").endswith(".csv")


def test_single_column_fallback():
    content = b"address\nuser@example.com\n"
    emails = _parse_emails_from_csv(content)
    assert emails == ["user@example.com"]


def test_duplicate_rows_are_parsed_then_deduped_by_api_layer():
    content = b"email\na@b.com\na@b.com\nc@d.com\n"
    emails = _parse_emails_from_csv(content)
    assert emails == ["a@b.com", "a@b.com", "c@d.com"]
    unique = list(dict.fromkeys(e.lower() for e in emails))
    assert unique == ["a@b.com", "c@d.com"]
