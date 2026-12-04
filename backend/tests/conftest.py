"""Shared test bootstrap — disable aggressive rate limits for suite runs."""

from __future__ import annotations

import os

# Must run before app/settings import in test modules.
os.environ["RATE_LIMIT_PER_MINUTE"] = "100000"
