from app.services.enrichment import (
    detect_smtp_provider,
    is_free_email_domain,
    parse_name_from_local,
    suggest_did_you_mean,
)
from app.services.validator import validate_email_address


def test_free_email_detection():
    assert is_free_email_domain("gmail.com") is True
    assert is_free_email_domain("newrocket.com") is False


def test_did_you_mean_typo():
    assert suggest_did_you_mean("anmol", "gmial.com") == "anmol@gmail.com"


def test_name_parse():
    first, last = parse_name_from_local("anmol.bhoyar")
    assert first == "Anmol"
    assert last == "Bhoyar"
    assert parse_name_from_local("anmolbhoyar1711") == (None, None)


def test_smtp_provider_microsoft():
    provider = detect_smtp_provider(
        [{"host": "newrocket-com.mail.protection.outlook.com", "preference": 0}]
    )
    assert provider == "microsoft"


def test_unknown_mx_host_is_not_claimed_as_a_provider():
    assert detect_smtp_provider([{"host": "predi.com", "preference": 0}]) is None


def test_validate_includes_detail_fields():
    result = validate_email_address("anmol.bhoyar@gmial.com", include_domain_age=False)
    assert result.account == "anmol.bhoyar"
    assert result.domain == "gmial.com"
    assert result.did_you_mean == "anmol.bhoyar@gmail.com"
    assert result.firstname == "Anmol"
    assert result.lastname == "Bhoyar"
    assert result.sub_status in {"possible_typo", "no_dns_entries", "does_not_accept_mail", "failed_syntax_check"}
    assert len(result.verification_gates) >= 5


def test_disposable_domain_is_not_reported_as_typo():
    from app.services.enrichment import suggest_did_you_mean

    assert suggest_did_you_mean("fatima", "yopmail.com") is None
    assert suggest_did_you_mean("smehta", "gmal.com") == "smehta@gmail.com"
