"""Can this server get real answers from mail servers? (Admin → Monitoring)

Mailbox-level results need four things on the host running the API:
mailbox checks turned on, a server name (HELO) and a sender domain that exist in
DNS, and outbound port 25 from an IP that mail servers do not refuse. The live
tests ask Google and Microsoft (who host most business mail) about a made-up
mailbox: a trusted sender gets an answer such as "550 5.1.1 does not exist"; a
blocked port times out; a blocklisted IP is refused (5.7.x, e.g. Spamhaus).
"""

from __future__ import annotations

import smtplib

from app.config import get_settings
from app.services.dns_check import check_dns_mx
from app.services.dns_resolver import make_resolver
from app.services.smtp_check import (
    _MailFromRejected,
    _close_quietly,
    _open_session,
    classify_rcpt_response,
    generate_unlikely_local_part,
)

# (check id, label, a domain hosted by that provider)
LIVE_CHECKS = (
    ("google", "Google's mail servers answer our checks", "gmail.com"),
    ("microsoft", "Microsoft's mail servers answer our checks (Outlook, Microsoft 365)", "outlook.com"),
)


def _in_dns(name: str, *rtypes: str) -> bool:
    resolver = make_resolver()
    for rtype in rtypes:
        try:
            resolver.resolve(name, rtype)
            return True
        except Exception:  # noqa: BLE001 - NXDOMAIN, no answer, timeout
            continue
    return False


def _live_check(domain: str, timeout: int) -> tuple[bool, str]:
    hosts = check_dns_mx(domain).hosts
    if not hosts:
        return False, f"Could not look up the mail servers of {domain}: DNS is not working here."
    host = hosts[0]["host"]
    port = get_settings().smtp_port
    server = None
    try:
        server = _open_session(host, timeout)
        code, message = server.rcpt(f"{generate_unlikely_local_part()}@{domain}")
        result = classify_rcpt_response(host, code, message)
    except _MailFromRejected as exc:
        return False, f"{host} rejected our sender address (code {exc.code}): {exc.text}"
    except smtplib.SMTPResponseException as exc:
        result = classify_rcpt_response(host, int(exc.smtp_code), exc.smtp_error)
    except Exception as exc:  # noqa: BLE001 - connection refused / timeout / network
        return False, (
            f"Could not talk to {host} on port {port} ({type(exc).__name__}). Outbound port "
            f"{port} is probably blocked on this host, so no mailbox can be checked."
        )
    finally:
        _close_quietly(server)

    if result.kind == "antispam":
        return False, f"Refused because of this server's IP or reputation. {result.reason}"
    if result.status in {"rejected", "accepted"} or result.testable:
        return True, f"{host} answered our check about a made-up mailbox: {result.reason}"
    return False, result.reason or f"{host} gave an unexpected answer"


def smtp_readiness() -> dict:
    s = get_settings()
    sender_domain = s.smtp_mail_from.rsplit("@", 1)[-1]
    checks: list[dict] = []

    def add(check_id: str, label: str, ok: bool, detail: str) -> None:
        checks.append({"id": check_id, "label": label, "ok": ok, "detail": detail})

    add(
        "enabled",
        "Mailbox checks are turned on",
        s.smtp_check_enabled,
        "SMTP_CHECK_ENABLED=true"
        if s.smtp_check_enabled
        else "SMTP_CHECK_ENABLED=false: no mailbox is checked, so a closed mailbox on a working "
        "domain still shows as valid.",
    )
    helo_ok = _in_dns(s.smtp_helo_host, "A", "AAAA")
    add(
        "helo",
        "Server name (HELO) exists in DNS",
        helo_ok,
        f"{s.smtp_helo_host} resolves"
        if helo_ok
        else f"{s.smtp_helo_host} does not exist in DNS. Set SMTP_HELO_HOST to a name you own that "
        "points to this server's IP, with matching reverse DNS (PTR).",
    )
    sender_ok = _in_dns(sender_domain, "MX", "A")
    add(
        "sender",
        "Sender domain exists in DNS",
        sender_ok,
        f"{sender_domain} exists"
        if sender_ok
        else f"{sender_domain} does not exist in DNS, and many mail servers refuse senders from "
        "domains that do not exist. Set SMTP_MAIL_FROM to an address on a domain you own.",
    )
    for check_id, label, domain in LIVE_CHECKS:
        if s.smtp_check_enabled:
            add(check_id, label, *_live_check(domain, s.smtp_timeout_seconds))
        else:
            add(check_id, label, False, "Not run: mailbox checks are turned off.")

    return {"ready": all(c["ok"] for c in checks), "checks": checks}
