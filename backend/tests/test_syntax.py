import pytest

from app.services.syntax_check import check_syntax


def test_valid_syntax():
    result = check_syntax("john.doe@example.com")
    assert result.passed is True
    assert result.normalized_email is not None
    assert result.domain == "example.com"
    assert result.local_part == "john.doe"


def test_invalid_syntax_malformed():
    result = check_syntax("not-an-email")
    assert result.passed is False
    assert result.reason is not None
    assert result.normalized_email is None


def test_empty_email():
    result = check_syntax("   ")
    assert result.passed is False
    assert "empty" in (result.reason or "").lower()


def test_trims_whitespace():
    result = check_syntax("  user@example.com  ")
    assert result.passed is True
    assert "user@example.com" in (result.normalized_email or "")


@pytest.mark.parametrize("email", ["john_doe@gmail.com", "john-doe@gmail.com", "josé@gmail.com", "o'brien@googlemail.com"])
def test_gmail_username_rules(email):
    result = check_syntax(email)
    assert not result.passed
    assert "Gmail" in result.reason


@pytest.mark.parametrize(
    "email", ["john.doe@gmail.com", "John.Doe99@Gmail.com", "john+news_2026@gmail.com", "john_doe@company-vm.com"]
)
def test_gmail_rule_allows_real_gmail_and_other_domains(email):
    assert check_syntax(email).passed
