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
