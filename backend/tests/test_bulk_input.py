import io

import pytest
from fastapi import HTTPException

from app.services.bulk_input import dedupe, parse_email_list


def test_semicolon_and_named_header():
    content = b"Name;Email Address\nA;a@x.com\nB;b@x.com\n"
    assert parse_email_list(content) == ["a@x.com", "b@x.com"]


def test_tab_separated():
    content = b"id\temail\n1\ta@x.com\n"
    assert parse_email_list(content) == ["a@x.com"]


def test_no_header_detects_email_column():
    content = b"Alice,alice@x.com\nBob,bob@x.com\n"
    assert parse_email_list(content) == ["alice@x.com", "bob@x.com"]


def test_unknown_header_picks_column_with_at_signs():
    content = b"name,contact\nA,a@x.com\nB,b@x.com\n"
    assert parse_email_list(content) == ["a@x.com", "b@x.com"]


def test_cp1252_file_is_accepted():
    content = "name,email\nJosé,jose@x.com\n".encode("cp1252")
    assert parse_email_list(content) == ["jose@x.com"]


def test_display_name_and_mailto_are_cleaned():
    content = b'email\n"Jane Doe <jane@x.com>"\nmailto:joe@x.com\n'
    assert parse_email_list(content) == ["jane@x.com", "joe@x.com"]


def test_xlsx_parsing():
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["Full name", "Work Email"])
    ws.append(["A", "a@x.com"])
    ws.append([None, None])
    ws.append(["B", "b@x.com"])
    buf = io.BytesIO()
    wb.save(buf)
    assert parse_email_list(buf.getvalue(), "list.xlsx") == ["a@x.com", "b@x.com"]


def test_no_email_column_is_rejected():
    with pytest.raises(HTTPException) as exc:
        parse_email_list(b"name,phone\nAlice,123\n")
    assert exc.value.status_code == 400


def test_dedupe_is_case_insensitive_and_keeps_order():
    assert dedupe(["A@x.com", "b@x.com", "a@X.com"]) == ["A@x.com", "b@x.com"]
