"""Email authentication DNS checks: MX, SPF, DKIM and DMARC.

Design rules (they are what makes the answers trustworthy):

* A record that does not exist (NXDOMAIN / no answer) is reported as
  ``missing``. A lookup that failed (timeout, SERVFAIL) is reported as
  ``unknown`` — never as missing. A slow resolver must not make a correctly
  configured domain look broken.
* Records are validated against their RFCs, not just "something is there":
  SPF RFC 7208, DKIM RFC 6376, DMARC RFC 7489, null MX RFC 7505.
* DKIM cannot be proven absent without the selector, so a miss on the common
  selectors is ``not_found`` (with the list that was checked), and the caller
  can pass the real selector for a definitive answer.
"""

from __future__ import annotations

import base64
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import dns.exception
import dns.resolver

from app.services.dns_resolver import make_resolver
from app.services.provider_policy import mx_provider_key

# --------------------------------------------------------------------------- #
# Domain input
# --------------------------------------------------------------------------- #

_DOMAIN_RE = re.compile(
    r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{2,63}$"
)
_SELECTOR_RE = re.compile(r"^[a-z0-9](?:[a-z0-9._-]{0,62})$")


def normalize_domain(raw: str | None) -> str | None:
    """Accept what customers paste (URL, email, IDN, trailing dot) → ASCII domain.

    Returns None when the input is not a syntactically valid domain name.
    """
    value = (raw or "").strip().lower()
    if not value:
        return None
    if "://" in value:
        value = urlparse(value).hostname or ""
    value = value.split("/", 1)[0].split("?", 1)[0]
    if "@" in value:
        value = value.rsplit("@", 1)[1]
    value = value.strip().strip(".")
    if ":" in value:  # host:port
        value = value.split(":", 1)[0]
    try:
        value = value.encode("idna").decode("ascii")  # bücher.de → xn--bcher-kva.de
    except UnicodeError:
        return None
    if not _DOMAIN_RE.match(value):
        return None
    if value.rsplit(".", 1)[1].isdigit():  # 1.2.3.4 is an IP, not a domain
        return None
    return value


def organizational_domain(domain: str) -> str:
    """Approximate registrable domain (mail.acme.co.uk → acme.co.uk)."""
    return mx_provider_key(domain)


# --------------------------------------------------------------------------- #
# DNS lookups that distinguish "absent" from "lookup failed"
# --------------------------------------------------------------------------- #


@dataclass
class Lookup:
    state: str  # found | absent | error
    values: list[Any] = field(default_factory=list)
    error: str | None = None


def _resolver() -> dns.resolver.Resolver:
    return make_resolver()


def _query(name: str, rtype: str) -> Lookup:
    try:
        answers = _resolver().resolve(name, rtype)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return Lookup("absent")
    except dns.resolver.NoNameservers:
        return Lookup("error", error="No nameserver answered (SERVFAIL/refused)")
    except dns.exception.Timeout:
        return Lookup("error", error="DNS lookup timed out")
    except dns.exception.DNSException as exc:
        return Lookup("error", error=f"DNS error: {type(exc).__name__}")
    return Lookup("found", list(answers))


def lookup_txt(name: str) -> Lookup:
    res = _query(name, "TXT")
    if res.state != "found":
        return res
    records: list[str] = []
    for rdata in res.values:
        parts = [p.decode("utf-8", "replace") if isinstance(p, bytes) else str(p) for p in rdata.strings]
        records.append("".join(parts))
    return Lookup("found", records)


def lookup_addresses(name: str) -> Lookup:
    """A + AAAA. Found if either family exists; error only if both failed."""
    v4 = _query(name, "A")
    v6 = _query(name, "AAAA")
    ips = [str(r) for r in v4.values] + [str(r) for r in v6.values]
    if ips:
        return Lookup("found", ips)
    if v4.state == "error" and v6.state == "error":
        return Lookup("error", error=v4.error)
    if v4.state == "error" or v6.state == "error":
        return Lookup("error", error=v4.error or v6.error)
    return Lookup("absent")


# --------------------------------------------------------------------------- #
# MX
# --------------------------------------------------------------------------- #


def analyze_mx(domain: str) -> dict[str, Any]:
    res = _query(domain, "MX")
    if res.state == "error":
        return {"ok": False, "state": "unknown", "hosts": [], "null_mx": False,
                "issues": [f"MX lookup failed: {res.error}"]}
    hosts = sorted(
        (
            {"host": str(r.exchange).rstrip(".").lower(), "preference": int(r.preference)}
            for r in res.values
        ),
        key=lambda h: h["preference"],
    )
    if res.state == "absent" or not hosts:
        return {"ok": False, "state": "missing", "hosts": [], "null_mx": False,
                "issues": ["No MX records found — the domain cannot receive email"]}
    if len(hosts) == 1 and hosts[0]["host"] in {"", "."}:
        return {"ok": False, "state": "null_mx", "hosts": [], "null_mx": True,
                "issues": ["Null MX (RFC 7505): the domain explicitly accepts no email"]}

    issues: list[str] = []
    targets = [h for h in hosts if h["host"]][:5]
    with ThreadPoolExecutor(max_workers=len(targets) or 1) as pool:
        resolved = list(pool.map(lambda h: lookup_addresses(h["host"]), targets))
    unresolved = 0
    for host, lk in zip(targets, resolved):
        host["resolves"] = None if lk.state == "error" else lk.state == "found"
        if lk.state == "absent":
            unresolved += 1
            issues.append(f"MX host {host['host']} does not resolve to an IP address")
    if unresolved == len(targets):
        return {"ok": False, "state": "broken", "hosts": hosts, "null_mx": False, "issues": issues}
    return {"ok": True, "state": "found", "hosts": hosts, "null_mx": False, "issues": issues}


# --------------------------------------------------------------------------- #
# SPF (RFC 7208)
# --------------------------------------------------------------------------- #

_SPF_LOOKUP_MECHS = {"include", "a", "mx", "ptr", "exists"}
SPF_MAX_LOOKUPS = 10
_SPF_MAX_FETCHES = 25  # bound total work on pathological include trees


def _spf_records(txts: list[str]) -> list[str]:
    return [t.strip() for t in txts if re.match(r"^v=spf1(\s|$)", t.strip(), re.I)]


def _count_spf_lookups(record: str, seen: set[str], budget: list[int]) -> tuple[int, list[str]]:
    """Recursively count DNS-querying terms. Returns (count, problems)."""
    count = 0
    problems: list[str] = []
    for term in record.split()[1:]:
        t = term.lower()
        if t.startswith("redirect="):
            name, arg = "redirect", t[len("redirect="):]
        elif "=" in t.split(":", 1)[0]:
            continue  # other modifiers (exp=…) cost no lookup
        else:
            mech, _, arg = t.lstrip("+-~?").partition(":")
            name = mech.split("/", 1)[0]  # "a/24", "mx/24"
        if name not in _SPF_LOOKUP_MECHS and name != "redirect":
            continue
        count += 1
        if name not in {"include", "redirect"} or not arg or "%{" in arg:
            continue
        target = arg.strip(".")
        if target in seen:
            problems.append(f"SPF include loop at {target}")
            continue
        if budget[0] <= 0:
            problems.append("SPF include tree too large to evaluate fully")
            continue
        budget[0] -= 1
        seen.add(target)
        child = lookup_txt(target)
        if child.state == "error":
            problems.append(f"Could not fetch SPF for {target}: {child.error}")
            continue
        child_records = _spf_records(child.values)
        if not child_records:
            problems.append(f"{name} target {target} has no SPF record (permerror)")
            continue
        sub_count, sub_problems = _count_spf_lookups(child_records[0], seen, budget)
        count += sub_count
        problems.extend(sub_problems)
    return count, problems


def analyze_spf(domain: str) -> dict[str, Any]:
    res = lookup_txt(domain)
    if res.state == "error":
        return {"ok": False, "state": "unknown", "records": [], "issues": [f"SPF lookup failed: {res.error}"]}
    records = _spf_records(res.values)
    if not records:
        return {"ok": False, "state": "missing", "records": [],
                "issues": ["SPF record missing — receivers cannot verify your sending servers"]}
    if len(records) > 1:
        return {"ok": False, "state": "invalid", "records": records,
                "issues": [f"{len(records)} SPF records published; exactly one is allowed (permerror, RFC 7208 §4.5)"]}

    record = records[0]
    issues: list[str] = []
    terms = [t.lower() for t in record.split()[1:]]
    all_term = next((t for t in terms if t.lstrip("+-~?") == "all"), None)
    qualifier = None
    if all_term is not None:
        qualifier = all_term[0] if all_term[0] in "+-~?" else "+"
    has_redirect = any(t.startswith("redirect=") for t in terms)

    lookups, problems = _count_spf_lookups(record, {domain}, [_SPF_MAX_FETCHES])
    issues.extend(problems)
    state = "pass"
    if lookups > SPF_MAX_LOOKUPS:
        state = "invalid"
        issues.append(f"SPF needs {lookups} DNS lookups; the limit is {SPF_MAX_LOOKUPS} (permerror)")
    if any("permerror" in p for p in problems):
        state = "invalid"
    if qualifier == "+":
        state = "invalid" if state == "invalid" else "warning"
        issues.append("SPF ends in +all — anyone on the internet may send as this domain")
    elif qualifier == "?":
        state = "invalid" if state == "invalid" else "warning"
        issues.append("SPF ends in ?all (neutral) — provides no protection")
    elif qualifier is None and not has_redirect:
        state = "invalid" if state == "invalid" else "warning"
        issues.append("SPF has no 'all' mechanism; add ~all or -all")
    if any(t.lstrip("+-~?").startswith("ptr") for t in terms):
        state = "invalid" if state == "invalid" else "warning"
        issues.append("SPF uses the 'ptr' mechanism, which RFC 7208 says not to use")

    return {
        "ok": state in {"pass", "warning"},
        "state": state,
        "records": records,
        "all": {"+": "pass", "-": "fail", "~": "softfail", "?": "neutral"}.get(qualifier or "", None),
        "dns_lookups": lookups,
        "issues": issues,
    }


# --------------------------------------------------------------------------- #
# DKIM (RFC 6376)
# --------------------------------------------------------------------------- #

COMMON_DKIM_SELECTORS = (
    "default", "google", "selector1", "selector2", "k1", "k2", "k3",
    "s1", "s2", "mail", "dkim", "smtp", "mx", "sig1", "fm1", "fm2", "fm3",
    "zoho", "zmail", "protonmail", "mandrill", "everlytickey1", "mxvault",
)


def _parse_tags(record: str) -> dict[str, str]:
    tags: dict[str, str] = {}
    for chunk in record.split(";"):
        if "=" in chunk:
            k, v = chunk.split("=", 1)
            tags[k.strip().lower()] = re.sub(r"\s+", "", v.strip())
    return tags


def _dkim_key_bits(key_type: str, b64: str) -> int | None:
    try:
        der = base64.b64decode(b64, validate=False)
    except (ValueError, TypeError):
        return None
    if key_type == "ed25519":
        return 256
    try:
        from cryptography.hazmat.primitives.serialization import load_der_public_key

        return int(load_der_public_key(der).key_size)  # type: ignore[union-attr]
    except Exception:  # noqa: BLE001
        return None


def _dkim_lookup(selector: str, domain: str) -> tuple[str, Lookup]:
    return selector, lookup_txt(f"{selector}._domainkey.{domain}")


def analyze_dkim(domain: str, selector: str | None = None) -> dict[str, Any]:
    selectors = list(COMMON_DKIM_SELECTORS)
    custom = (selector or "").strip().lower()
    if custom:
        if not _SELECTOR_RE.match(custom):
            return {"ok": False, "state": "invalid_selector", "selectors": [], "checked_selectors": [],
                    "issues": [f"'{selector}' is not a valid DKIM selector"]}
        selectors = [custom]

    with ThreadPoolExecutor(max_workers=min(12, len(selectors))) as pool:
        results = list(pool.map(lambda s: _dkim_lookup(s, domain), selectors))

    found: list[dict[str, Any]] = []
    issues: list[str] = []
    errors = 0
    for sel, lk in results:
        if lk.state == "error":
            errors += 1
            continue
        for rec in lk.values:
            tags = _parse_tags(rec)
            if "p" not in tags or (tags.get("v") and tags["v"].upper() != "DKIM1"):
                continue
            key_type = (tags.get("k") or "rsa").lower()
            entry: dict[str, Any] = {"selector": sel, "record": rec[:180], "key_type": key_type}
            if not tags["p"]:
                entry["revoked"] = True
                issues.append(f"DKIM key at selector '{sel}' is revoked (empty p=)")
            else:
                bits = _dkim_key_bits(key_type, tags["p"])
                entry["key_bits"] = bits
                if key_type == "rsa" and bits is not None and bits < 1024:
                    issues.append(f"DKIM key '{sel}' is only {bits}-bit; receivers ignore keys under 1024")
                elif key_type == "rsa" and bits is not None and bits < 2048:
                    issues.append(f"DKIM key '{sel}' is {bits}-bit; 2048-bit is recommended")
            found.append(entry)
            break

    usable = [f for f in found if not f.get("revoked")]
    if usable:
        state = "found"
    elif errors == len(selectors):
        state = "unknown"
        issues.append("DKIM lookups failed (DNS errors); try again")
    elif custom:
        state = "missing"
        issues.append(f"No DKIM key published at {custom}._domainkey.{domain}")
    else:
        state = "not_found"
        issues.append(
            "No DKIM key at the common selectors checked. Enter your provider's "
            "selector for a definitive check."
        )
    return {
        "ok": bool(usable),
        "state": state,
        "selectors": found,
        "checked_selectors": selectors,
        "issues": issues,
    }


# --------------------------------------------------------------------------- #
# DMARC (RFC 7489)
# --------------------------------------------------------------------------- #

_DMARC_RE = re.compile(r"^v\s*=\s*DMARC1\s*(;|$)", re.I)


def _dmarc_records(txts: list[str]) -> list[str]:
    return [t.strip() for t in txts if _DMARC_RE.match(t.strip())]


def parse_dmarc(record: str) -> dict[str, Any]:
    tags = _parse_tags(record)
    return {
        "p": tags.get("p"),
        "sp": tags.get("sp"),
        "rua": tags.get("rua"),
        "ruf": tags.get("ruf"),
        "pct": tags.get("pct"),
        "adkim": tags.get("adkim"),
        "aspf": tags.get("aspf"),
        "raw": record,
    }


def analyze_dmarc(domain: str) -> dict[str, Any]:
    res = lookup_txt(f"_dmarc.{domain}")
    if res.state == "error":
        return {"ok": False, "state": "unknown", "records": [], "policy": parse_dmarc("") | {"raw": None},
                "inherited_from": None, "issues": [f"DMARC lookup failed: {res.error}"]}
    records = _dmarc_records(res.values) if res.state == "found" else []
    inherited_from = None

    if not records:
        org = organizational_domain(domain)
        if org != domain:
            parent = lookup_txt(f"_dmarc.{org}")
            if parent.state == "error":
                return {"ok": False, "state": "unknown", "records": [],
                        "policy": parse_dmarc("") | {"raw": None}, "inherited_from": None,
                        "issues": [f"DMARC lookup for {org} failed: {parent.error}"]}
            records = _dmarc_records(parent.values) if parent.state == "found" else []
            if records:
                inherited_from = org

    if not records:
        return {"ok": False, "state": "missing", "records": [],
                "policy": {"p": None, "rua": None, "pct": None, "raw": None},
                "inherited_from": None,
                "issues": [f"DMARC record missing at _dmarc.{domain}"]}
    if len(records) > 1:
        return {"ok": False, "state": "invalid", "records": records, "policy": parse_dmarc(records[0]),
                "inherited_from": inherited_from,
                "issues": ["Multiple DMARC records published; receivers ignore all of them"]}

    policy = parse_dmarc(records[0])
    issues: list[str] = []
    p = (policy.get("p") or "").lower()
    if not p:
        if policy.get("rua"):
            p = "none"  # RFC 7489 §6.6.3: treat as p=none when rua is valid
            issues.append("DMARC record has no p= tag; treated as p=none")
        else:
            return {"ok": False, "state": "invalid", "records": records, "policy": policy,
                    "inherited_from": inherited_from,
                    "issues": ["DMARC record has no p= policy tag"]}
    if p not in {"none", "quarantine", "reject"}:
        return {"ok": False, "state": "invalid", "records": records, "policy": policy,
                "inherited_from": inherited_from,
                "issues": [f"Invalid DMARC policy p={p}"]}

    effective = p
    if inherited_from:
        effective = (policy.get("sp") or p).lower()
        issues.append(f"No record on {domain}; the policy of {inherited_from} applies")
    pct = policy.get("pct")
    if pct is not None:
        if not pct.isdigit() or not 0 <= int(pct) <= 100:
            issues.append(f"Invalid pct={pct}; receivers use 100")
        elif int(pct) < 100 and effective != "none":
            issues.append(f"Policy applies to only {pct}% of failing mail")
    if not policy.get("rua"):
        issues.append("No rua= address — you will not receive aggregate reports")

    return {
        "ok": True,
        "state": "monitoring" if effective == "none" else "enforced",
        "records": records,
        "policy": policy,
        "effective_policy": effective,
        "inherited_from": inherited_from,
        "issues": issues,
    }


# --------------------------------------------------------------------------- #
# Public entry points (response shapes are consumed by the frontend)
# --------------------------------------------------------------------------- #


def _grade(score: int) -> str:
    return "A" if score >= 95 else "B" if score >= 75 else "C" if score >= 50 else "D" if score >= 25 else "F"


def check_email_auth(domain: str, dkim_selector: str | None = None) -> dict[str, Any]:
    name = normalize_domain(domain)
    if not name:
        return {"ok": False, "error": "Enter a valid domain (e.g. example.com)"}

    with ThreadPoolExecutor(max_workers=4) as pool:
        f_mx = pool.submit(analyze_mx, name)
        f_spf = pool.submit(analyze_spf, name)
        f_dkim = pool.submit(analyze_dkim, name, dkim_selector)
        f_dmarc = pool.submit(analyze_dmarc, name)
        mx, spf, dkim, dmarc = f_mx.result(), f_spf.result(), f_dkim.result(), f_dmarc.result()

    score = 0
    score += 25 if mx["ok"] else 0
    score += 25 if spf["state"] == "pass" else 15 if spf["state"] == "warning" else 0
    score += 25 if dkim["ok"] else 0
    score += 25 if dmarc["state"] == "enforced" else 15 if dmarc["state"] == "monitoring" else 0

    unknown = [n for n, part in (("MX", mx), ("SPF", spf), ("DKIM", dkim), ("DMARC", dmarc))
               if part["state"] == "unknown"]
    issues = mx["issues"] + spf["issues"] + dkim["issues"] + dmarc["issues"]

    return {
        "ok": True,
        "domain": name,
        "score": score,
        "grade": _grade(score),
        "complete": not unknown,
        "incomplete_checks": unknown,
        "mx": mx,
        "spf": spf,
        "dkim": dkim,
        "dmarc": dmarc,
        "issues": issues,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


def check_dmarc(domain: str) -> dict[str, Any]:
    name = normalize_domain(domain)
    if not name:
        return {"ok": False, "error": "Enter a valid domain (e.g. example.com)"}
    dmarc = analyze_dmarc(name)
    recs: list[str] = []
    state = dmarc["state"]
    if state == "unknown":
        recs.append("The DMARC lookup failed. Try again in a minute.")
    elif state == "missing":
        recs.append(f"Publish a DMARC TXT record at _dmarc.{name}")
        recs.append(f"Start with: v=DMARC1; p=none; rua=mailto:dmarc-reports@{organizational_domain(name)}")
    elif state == "invalid":
        recs.append("Fix the DMARC record: " + "; ".join(dmarc["issues"]))
    else:
        p = dmarc.get("effective_policy")
        if p == "none":
            recs.append("Policy is monitor-only (p=none). Move to quarantine, then reject, after reviewing reports.")
        elif p == "quarantine":
            recs.append("Good progress. Move to p=reject once reports show all legitimate mail passes.")
        else:
            recs.append("Strong policy (p=reject). Keep monitoring aggregate reports.")
        if not dmarc["policy"].get("rua"):
            recs.append("Add rua=mailto:… to receive aggregate DMARC reports.")
    return {
        "ok": True,
        "domain": name,
        "present": state not in {"missing", "unknown"},
        "valid": dmarc["ok"],
        "state": state,
        "policy": dmarc["policy"],
        "effective_policy": dmarc.get("effective_policy"),
        "inherited_from": dmarc.get("inherited_from"),
        "records": dmarc["records"],
        "issues": dmarc["issues"],
        "recommendations": recs,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }
