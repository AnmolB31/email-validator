"""Shared test bootstrap — disable aggressive rate limits for suite runs."""

from __future__ import annotations

import os

# Must run before app/settings import in test modules.
os.environ["RATE_LIMIT_PER_MINUTE"] = "100000"
# Most suites sign up and use services straight away; the email verification
# gate itself is covered in test_email_verification.py (which turns it on).
os.environ["REQUIRE_EMAIL_VERIFICATION"] = "false"
