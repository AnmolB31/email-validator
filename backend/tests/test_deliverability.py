from app.services.deliverability import check_email_auth, find_email_candidates


def test_server_test_rejects_bad_domain():
    result = check_email_auth("not a domain")
    assert result["ok"] is False


def test_finder_requires_fields():
    result = find_email_candidates("", "Doe", "acme.com")
    assert result["ok"] is False


def test_finder_generates_patterns(monkeypatch):
    from app.services import deliverability

    class FakeResult:
        email = "jane.doe@acme.com"
        status = "valid"
        score = 90
        risk = "low"
        syntax_valid = True
        domain_valid = True
        mx_valid = True
        smtp_status = "unknown"
        reason = None

    monkeypatch.setattr(
        deliverability, "_validate_candidates", lambda emails: [FakeResult() for _ in emails]
    )
    result = find_email_candidates("Jane", "Doe", "acme.com")
    assert result["ok"] is True
    assert len(result["candidates"]) >= 5
    assert any(c["pattern"] == "first.last" for c in result["candidates"])
