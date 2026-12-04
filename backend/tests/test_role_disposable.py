from app.services.disposable_check import is_disposable_domain
from app.services.role_check import check_role_based


def test_role_account_detection():
    result = check_role_based("support")
    assert result.is_role_based is True
    assert result.prefix == "support"


def test_role_account_noreply():
    result = check_role_based("no-reply")
    assert result.is_role_based is True


def test_non_role_account():
    result = check_role_based("john.doe")
    assert result.is_role_based is False
    assert result.prefix is None


def test_disposable_domain_detection():
    assert is_disposable_domain("mailinator.com") is True
    assert is_disposable_domain("yopmail.com") is True


def test_non_disposable_domain():
    assert is_disposable_domain("gmail.com") is False
    assert is_disposable_domain("example.com") is False
