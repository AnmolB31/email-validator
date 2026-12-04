"""Refresh app/data/disposable_domains.txt from the community list (CC0).

Run monthly (cron) and restart the API:
    python scripts/update_disposable_domains.py
"""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

URL = (
    "https://raw.githubusercontent.com/disposable-email-domains/"
    "disposable-email-domains/main/disposable_email_blocklist.conf"
)
TARGET = Path(__file__).resolve().parents[1] / "app" / "data" / "disposable_domains.txt"
NEVER = {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "icloud.com", "proton.me"}


def main() -> int:
    with urllib.request.urlopen(URL, timeout=30) as res:  # noqa: S310 - fixed https URL
        fresh = {line.strip().lower() for line in res.read().decode().splitlines()}
    fresh = {d for d in fresh if d and not d.startswith("#")} - NEVER
    if len(fresh) < 1000:
        print("Downloaded list looks wrong; keeping the current file", file=sys.stderr)
        return 1
    current = {
        line.strip().lower()
        for line in TARGET.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    }
    merged = sorted((current | fresh) - NEVER)
    TARGET.write_text(
        "# Merged with github.com/disposable-email-domains/disposable-email-domains (CC0)\n"
        + "\n".join(merged)
        + "\n",
        encoding="utf-8",
    )
    print(f"{len(merged)} disposable domains ({len(merged) - len(current):+d})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
