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


def test_throwaway_mail_servers_are_recognised_on_unlisted_domains():
    from app.services.disposable_check import disposable_mx_provider

    for host in ("mx1.wabblywabble.com", "in.mb5p.com", "mail.beavis99.com", "generator.email"):
        assert disposable_mx_provider([{"host": host}]), host
    for host in ("aspmx.l.google.com", "acme-com.mail.protection.outlook.com", "mx.zoho.in", "route1.mx.cloudflare.net"):
        assert disposable_mx_provider([{"host": host}]) is None, host


def test_disposable_list_never_contains_a_real_mailbox_provider():
    from app.services.disposable_check import is_disposable_domain
    from app.services.enrichment import TYPO_TARGETS, _load_free_domains

    assert [d for d in (*_load_free_domains(), *TYPO_TARGETS, "it.com", "kro.kr") if is_disposable_domain(d)] == []
