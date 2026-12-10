"""Refresh app/data/disposable_domains.txt from two public lists:

* github.com/disposable-email-domains/disposable-email-domains (CC0)
* github.com/7c/fakefilter (BSD 3-Clause, Copyright (c) 2022, 7c), updated daily

Run weekly (cron) and restart the API:
    python scripts/update_disposable_domains.py
"""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

URLS = (
    "https://raw.githubusercontent.com/disposable-email-domains/"
    "disposable-email-domains/main/disposable_email_blocklist.conf",
    "https://raw.githubusercontent.com/7c/fakefilter/main/txt/data.txt",
)
TARGET = Path(__file__).resolve().parents[1] / "app" / "data" / "disposable_domains.txt"
NEVER = {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "icloud.com", "proton.me"}
# Sold or given out as if they were a top-level domain: listing one would flag every
# real business under it
NEVER |= {"it.com", "kro.kr", "n-e.kr", "fr.nf", "f5.si"}


def main() -> int:
    fresh: set[str] = set()
    for url in URLS:
        with urllib.request.urlopen(url, timeout=30) as res:  # noqa: S310 - fixed https URL
            lines = {line.strip().lower() for line in res.read().decode().splitlines()}
        domains = {d for d in lines if d and not d.startswith("#")}
        if len(domains) < 1000:
            print(f"{url} looks wrong; keeping the current file", file=sys.stderr)
            return 1
        fresh |= domains
    current = {
        line.strip().lower()
        for line in TARGET.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    }
    merged = sorted((current | fresh) - NEVER)
    TARGET.write_text(
        "# Merged with github.com/disposable-email-domains/disposable-email-domains (CC0)\n"
        "# and github.com/7c/fakefilter (BSD 3-Clause, Copyright (c) 2022, 7c)\n"
        + "\n".join(merged)
        + "\n",
        encoding="utf-8",
    )
    print(f"{len(merged)} disposable domains ({len(merged) - len(current):+d})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
