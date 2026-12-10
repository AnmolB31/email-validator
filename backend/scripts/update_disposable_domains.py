"""Refresh app/data/disposable_domains.txt from three public lists:

* github.com/disposable-email-domains/disposable-email-domains (CC0)
* github.com/7c/fakefilter (BSD 3-Clause, Copyright (c) 2022, 7c), updated daily
* github.com/disposable/disposable-email-domains (MIT), updated daily: only the domains it
  reads from the throwaway services themselves. The lists it copies contain real companies.

The file also holds the mail servers of throwaway services (e.g. wabblywabble.com): any
domain whose mail goes there is disposable, even one no list knows yet.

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
    # Lines are "source:domain"
    "https://raw.githubusercontent.com/disposable/disposable-email-domains/master/domains_source_map.txt",
)
# Sources of the third list that are other people's lists, not a throwaway service
COPIED_LISTS = ("https://raw.", "https://gist.", "https://throwaway.cloud")
TARGET = Path(__file__).resolve().parents[1] / "app" / "data" / "disposable_domains.txt"
FREE_MAIL = TARGET.with_name("free_email_domains.txt")
# Sold or given out as if they were a top-level domain: listing one would flag every
# real business under it
NEVER = {"it.com", "kro.kr", "n-e.kr", "fr.nf", "f5.si"}


def _domains(text: str) -> set[str]:
    found: set[str] = set()
    for line in text.splitlines():
        line = line.strip().lower()
        if not line or line.startswith("#"):
            continue
        source, _, domain = line.rpartition(":")
        if not source.startswith(COPIED_LISTS):
            found.add(domain)
    return found


def main() -> int:
    fresh: set[str] = set()
    for url in URLS:
        with urllib.request.urlopen(url, timeout=30) as res:  # noqa: S310 - fixed https URL
            domains = _domains(res.read().decode())
        if len(domains) < 1000:
            print(f"{url} looks wrong; keeping the current file", file=sys.stderr)
            return 1
        fresh |= domains
    current = _domains(TARGET.read_text(encoding="utf-8"))
    never = NEVER | _domains(FREE_MAIL.read_text(encoding="utf-8"))
    merged = sorted((current | fresh) - never)
    TARGET.write_text(
        "# Merged with github.com/disposable-email-domains/disposable-email-domains (CC0),\n"
        "# github.com/7c/fakefilter (BSD 3-Clause, Copyright (c) 2022, 7c)\n"
        "# and github.com/disposable/disposable-email-domains (MIT, see LICENSE-disposable.md)\n"
        + "\n".join(merged)
        + "\n",
        encoding="utf-8",
    )
    print(f"{len(merged)} disposable domains ({len(merged) - len(current):+d})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
