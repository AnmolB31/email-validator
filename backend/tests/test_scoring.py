from app.services.scoring import compute_score


def test_invalid_syntax_score_zero():
    result = compute_score(
        syntax_ok=False,
        domain_ok=False,
        mx_ok=False,
        disposable=False,
        role_based=False,
        smtp_status="skipped",
        catch_all=None,
    )
    assert result.score == 0
    assert result.status == "invalid"
    assert result.risk == "high"
    assert any("syntax" in r.lower() for r in result.reasons)


def test_valid_clean_address():
    result = compute_score(
        syntax_ok=True,
        domain_ok=True,
        mx_ok=True,
        disposable=False,
        role_based=False,
        smtp_status="accepted",
        smtp_confident=True,
        catch_all=False,
    )
    assert result.score >= 80
    assert result.status == "valid"
    assert result.risk == "low"


def test_role_based_address_is_not_valid_even_when_smtp_accepts():
    result = compute_score(
        syntax_ok=True,
        domain_ok=True,
        mx_ok=True,
        disposable=False,
        role_based=True,
        smtp_status="accepted",
        smtp_confident=True,
        catch_all=False,
    )
    assert result.status == "risky"
    assert result.send_recommendation == "caution"


def test_disposable_and_unconfirmed_mailbox_are_risky():
    result = compute_score(
        syntax_ok=True,
        domain_ok=True,
        mx_ok=True,
        disposable=True,
        role_based=False,
        smtp_status="skipped",
        catch_all=None,
    )
    assert result.score == 55
    assert result.status == "risky"
    assert any("disposable" in r.lower() for r in result.reasons)


def test_role_penalty():
    result = compute_score(
        syntax_ok=True,
        domain_ok=True,
        mx_ok=True,
        disposable=False,
        role_based=True,
        smtp_status="skipped",
        catch_all=None,
    )
    assert result.score == 80
    assert result.status == "risky"
    assert any("role" in r.lower() for r in result.reasons)


def test_smtp_confident_reject_major_penalty():
    result = compute_score(
        syntax_ok=True,
        domain_ok=True,
        mx_ok=True,
        disposable=False,
        role_based=False,
        smtp_status="rejected",
        catch_all=False,
        smtp_confident=True,
    )
    assert result.score <= 55
    assert result.status == "invalid"
    assert any("does not exist" in r.lower() for r in result.reasons)


def test_full_mailbox_reason_names_the_real_cause():
    result = compute_score(
        syntax_ok=True,
        domain_ok=True,
        mx_ok=True,
        disposable=False,
        role_based=False,
        smtp_status="rejected",
        catch_all=False,
        smtp_confident=True,
        smtp_kind="mailbox_full",
    )
    assert result.status == "invalid"
    assert any("mailbox is full" in r.lower() for r in result.reasons)


def test_smtp_ambiguous_reject_not_hard_invalid():
    result = compute_score(
        syntax_ok=True,
        domain_ok=True,
        mx_ok=True,
        disposable=False,
        role_based=False,
        smtp_status="rejected",
        catch_all=None,
        smtp_confident=False,
    )
    assert result.status == "unknown"
    assert result.score == 75


def test_smtp_unknown_is_not_reported_as_valid():
    result = compute_score(
        syntax_ok=True,
        domain_ok=True,
        mx_ok=True,
        disposable=False,
        role_based=False,
        smtp_status="unknown",
        catch_all=None,
        smtp_confident=False,
    )
    assert result.status == "unknown"
    assert result.risk == "unknown"
    assert result.score == 75
    assert result.send_recommendation == "caution"


def test_smtp_blocked_is_unknown_never_valid():
    """Port 25 blocked on our side: the mailbox was never checked."""
    result = compute_score(
        syntax_ok=True,
        domain_ok=True,
        mx_ok=True,
        disposable=False,
        role_based=False,
        smtp_status="blocked",
        catch_all=None,
        strict=False,
    )
    assert result.status == "unknown"
    assert result.score == 75
    assert result.send_recommendation == "caution"
    assert "port 25" in result.reasons[0]


def test_ip_refused_by_mail_server_is_unknown_never_valid():
    """e.g. Microsoft 365: '550 5.7.1 ... blocked using Spamhaus' is about us, not the mailbox."""
    result = compute_score(
        syntax_ok=True,
        domain_ok=True,
        mx_ok=True,
        disposable=False,
        role_based=False,
        smtp_status="unknown",
        smtp_testable=False,
        smtp_kind="antispam",
        catch_all=None,
        strict=False,
    )
    assert result.status == "unknown"
    assert "refused the check" in result.reasons[0]


def test_smtp_blocked_is_unknown_in_strict_mode():
    result = compute_score(
        syntax_ok=True,
        domain_ok=True,
        mx_ok=True,
        disposable=False,
        role_based=False,
        smtp_status="blocked",
        catch_all=None,
        strict=True,
    )
    assert result.status == "unknown"
    assert result.send_recommendation == "caution"


def test_smtp_timeout_is_unknown_not_invalid_or_safe_to_send():
    result = compute_score(
        syntax_ok=True,
        domain_ok=True,
        mx_ok=True,
        disposable=False,
        role_based=False,
        smtp_status="timeout",
        catch_all=None,
        strict=True,
    )
    assert result.status == "unknown"
    assert result.risk == "unknown"
    assert result.score == 75
    assert result.send_recommendation == "caution"
    assert any("did not answer" in reason.lower() for reason in result.reasons)


def test_major_provider_untestable_unknown_is_valid_medium():
    result = compute_score(
        syntax_ok=True,
        domain_ok=True,
        mx_ok=True,
        disposable=False,
        role_based=False,
        smtp_status="unknown",
        smtp_testable=False,
        smtp_kind="not_probed",
        catch_all=None,
        strict=False,
    )
    assert result.status == "valid"
    assert result.confidence == "medium"


def test_server_ambiguous_unknown_stays_unknown():
    result = compute_score(
        syntax_ok=True,
        domain_ok=True,
        mx_ok=True,
        disposable=False,
        role_based=False,
        smtp_status="unknown",
        smtp_testable=True,
        catch_all=None,
        strict=False,
    )
    assert result.status == "unknown"


def test_possible_typo_is_risky():
    result = compute_score(
        syntax_ok=True,
        domain_ok=True,
        mx_ok=True,
        disposable=False,
        role_based=False,
        smtp_status="skipped",
        catch_all=None,
        possible_typo=True,
        strict=False,
    )
    assert result.status == "risky"


def test_confirmed_valid_is_high_confidence():
    result = compute_score(
        syntax_ok=True,
        domain_ok=True,
        mx_ok=True,
        disposable=False,
        role_based=False,
        smtp_status="accepted",
        smtp_confident=True,
        catch_all=False,
    )
    assert result.status == "valid"
    assert result.confidence == "high"


def test_send_recommendation_do_not_send_on_syntax():
    result = compute_score(
        syntax_ok=False,
        domain_ok=False,
        mx_ok=False,
        disposable=False,
        role_based=False,
        smtp_status="skipped",
        catch_all=None,
    )
    assert result.send_recommendation == "do_not_send"


def test_catchall_penalty():
    result = compute_score(
        syntax_ok=True,
        domain_ok=True,
        mx_ok=True,
        disposable=False,
        role_based=False,
        smtp_status="accepted",
        smtp_confident=True,
        catch_all=True,
    )
    assert result.score == 80
    assert result.status == "risky"
    assert result.send_recommendation == "caution"
    assert any("catch-all" in r.lower() for r in result.reasons)


def test_classification_boundaries():
    mid = compute_score(
        syntax_ok=True,
        domain_ok=True,
        mx_ok=True,
        disposable=True,
        role_based=True,
        smtp_status="skipped",
        catch_all=None,
    )
    # Disposable (-35), role address (-10), and skipped SMTP (-10).
    assert mid.status == "risky"
    assert mid.score == 45
