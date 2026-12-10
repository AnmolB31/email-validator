"""Score our accuracy, and competitors', on a list whose right answers you know.

    python scripts/accuracy_test.py list.csv

The CSV needs the columns "email" and "expected" (valid or invalid). Add one column
per competitor with the status it gave (e.g. "zerobounce"), and it is scored the same
way. Only totals are printed, never addresses. Run it on the production server: mail
servers refuse home and office connections.
"""

from __future__ import annotations

import csv
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.bulk_engine import BulkEngine  # noqa: E402
from app.services.dns_check import check_dns_mx  # noqa: E402
from app.services.provider_policy import MAJOR_MAILBOX_PROVIDERS, mx_provider_key  # noqa: E402

# How each service words a definite answer; anything else is "undecided"
VALID_WORDS = {"valid", "ok", "good", "deliverable", "safe"}
INVALID_WORDS = {"invalid", "bad", "undeliverable"}


def verdict(status: str) -> str:
    word = (status or "").strip().lower()
    return "valid" if word in VALID_WORDS else "invalid" if word in INVALID_WORDS else "undecided"


def group_of(email: str, catch_all: bool | None) -> str:
    domain = email.rsplit("@", 1)[-1].lower()
    if catch_all is True:
        return "catch-all"
    if domain in MAJOR_MAILBOX_PROVIDERS:
        return domain
    hosts = check_dns_mx(domain).hosts
    return f"business: {mx_provider_key(hosts[0]['host'])}" if hosts else "no mail server"


def report(name: str, rows: list[tuple[str, str, str]]) -> None:
    """rows: (group, expected, verdict)"""
    print(f"\n{name}\n{'':32}{'emails':>8}{'correct':>10}{'bad→valid':>11}{'good→invalid':>14}{'undecided':>11}")
    groups: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for group, expected, got in rows:
        groups["ALL"].append((expected, got))
        groups[group].append((expected, got))
    for group, items in sorted(groups.items(), key=lambda g: -len(g[1]))[:15]:
        n = len(items)
        share = [
            sum(e == g for e, g in items),
            sum(e == "invalid" and g == "valid" for e, g in items),
            sum(e == "valid" and g == "invalid" for e, g in items),
            sum(g == "undecided" for _, g in items),
        ]
        print(f"{group[:31]:32}{n:>8}" + "".join(f"{100 * s / n:>{w}.1f}%" for s, w in zip(share, (9, 10, 13, 10))))


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    with open(sys.argv[1], newline="", encoding="utf-8-sig") as fh:
        rows = [
            {(k or "").strip().lower(): (v or "").strip() for k, v in r.items() if isinstance(v, str)}
            for r in csv.DictReader(fh)
        ]
    rows = [r for r in rows if r.get("email") and r.get("expected", "").lower() in ("valid", "invalid")]
    if not rows:
        print('No usable rows: the CSV needs "email" and "expected" (valid or invalid) columns.')
        return 2

    results = [None] * len(rows)
    for batch in BulkEngine().run([r["email"] for r in rows]):
        for idx, result in batch:
            results[idx] = result
    groups = [group_of(r["email"], getattr(res, "catch_all", None)) for r, res in zip(rows, results)]
    expected = [r["expected"].lower() for r in rows]

    ours = [verdict(res.status if res else "") for res in results]
    report("Vali-Mail", list(zip(groups, expected, ours)))
    for column in rows[0]:
        if column not in ("email", "expected"):
            report(column, list(zip(groups, expected, (verdict(r.get(column, "")) for r in rows))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
