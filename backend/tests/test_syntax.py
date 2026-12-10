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
    "email", ["john.doe@gmail.com", "John.Doe99@Gmail.com", "johnny+news_2026@gmail.com", "john_doe@company-vm.com"]
)
def test_gmail_rule_allows_real_gmail_and_other_domains(email):
    assert check_syntax(email).passed


@pytest.mark.parametrize("email", ["test@gmail.com", "a.b.c@googlemail.com", "a" * 31 + "@gmail.com"])
def test_gmail_names_have_6_to_30_characters(email):
    result = check_syntax(email)
    assert not result.passed
    assert "6 to 30" in result.reason


@pytest.mark.parametrize(
    "email", ["abcdef@gmail.com", "a.b.c.d.e@gmail.com", ".".join("a" * 30) + "@gmail.com", "a@company-vm.com"]
)
def test_gmail_length_rule_does_not_catch_real_names(email):
    assert check_syntax(email).passed


@pytest.mark.parametrize("email", ["o'brien@outlook.com", "josé@hotmail.com", "a&b@yahoo.com", "x!y@icloud.com"])
def test_names_big_providers_never_issue(email):
    assert not check_syntax(email).passed


@pytest.mark.parametrize(
    "email", ["a_b-c.d@yahoo.co.in", "Jane.Doe+news@outlook.com", "x@msn.com", "o'brien@company-vm.com"]
)
def test_provider_name_rule_allows_real_names(email):
    assert check_syntax(email).passed
