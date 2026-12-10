"""SMTP mailbox probing.

Two entry points:

* ``probe_mailbox`` — one address, one connection. Used by single /verify.
* ``probe_domain_session`` — many addresses on the same domain over ONE SMTP
  connection (EHLO / MAIL FROM once, many RCPT TO). Used by the bulk engine.
  Re-using the session is what makes 50k-row jobs fast: the expensive part of a
  probe is TCP connect + banner + EHLO, not the RCPT itself.

Both share a process-wide *dead host* cache so an MX host that does not answer
on port 25 costs one timeout, not one timeout per address.
"""

from __future__ import annotations

import hashlib
import secrets
import smtplib
import socket
import threading
import time
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from typing import Callable

import idna

from app.config import get_settings
from app.services.provider_policy import (
    HOST_MAILBOX_UNKNOWN_PHRASES,
    classify_smtp_reject_text,
    is_accept_all_provider,
    is_major_mailbox_provider,
    mx_provider_key,
    same_mailbox_provider,
)


def skip_probe_for(domain: str, mx_hosts: list[dict] | None = None) -> bool:
    """Accept-all providers are never probed; probe-blocking majors only on opt-in."""
    d = (domain or "").strip().lower().rstrip(".")
    if is_accept_all_provider(d, mx_hosts):
        return True
    return is_major_mailbox_provider(d) and d not in get_settings().probe_major_providers()


@dataclass
class SmtpResult:
    status: str  # accepted | rejected | unknown | blocked | timeout | skipped
    reason: str | None
    confident: bool = False  # True only when reject/accept is trusted for scoring
    # False when no mail server gave an opinion about this mailbox (provider
    # blocks probes, port 25 blocked, connection timeout, SMTP disabled,
    # time budget used up). True when a server actually answered RCPT.
    testable: bool = True
    # Temporary failure (4xx / greylisting) worth one more try later
    retryable: bool = False
    # Rejected: mailbox_unknown | mailbox_full | mailbox_disabled.
    # Not tested: not_probed (by design: provider never probed, checks turned off) or why
    # the check failed on our side: antispam | connection | timeout | budget | greylisted.
    kind: str | None = None


# Cache only confident recipient responses, briefly. Transient failures must be retried.
_SMTP_CACHE_TTL_SECONDS = 300
_SMTP_CACHE_MAX_ENTRIES = 8192
_smtp_cache: OrderedDict[str, tuple[float, SmtpResult]] = OrderedDict()
_smtp_cache_lock = threading.Lock()

# MX hosts that refused / timed out on port 25 recently.
_DEAD_HOST_TTL_SECONDS = 600
_DEAD_HOST_MAX_ENTRIES = 8192
_dead_hosts: OrderedDict[str, float] = OrderedDict()
_dead_hosts_lock = threading.Lock()


def clear_smtp_cache() -> None:
    with _smtp_cache_lock:
        _smtp_cache.clear()
    with _dead_hosts_lock:
        _dead_hosts.clear()


def mark_host_dead(host: str) -> None:
    with _dead_hosts_lock:
        _dead_hosts[host.lower()] = time.monotonic() + _DEAD_HOST_TTL_SECONDS
        _dead_hosts.move_to_end(host.lower())
        while len(_dead_hosts) > _DEAD_HOST_MAX_ENTRIES:
            _dead_hosts.popitem(last=False)


def is_host_dead(host: str) -> bool:
    key = host.lower()
    with _dead_hosts_lock:
        expires = _dead_hosts.get(key)
        if expires is None:
            return False
        if expires < time.monotonic():
            del _dead_hosts[key]
            return False
        return True


def _untestable(status: str, reason: str, kind: str | None = None) -> SmtpResult:
    kind = kind or ("timeout" if status == "timeout" else "connection")
    return SmtpResult(status=status, reason=reason, confident=False, testable=False, kind=kind)


def major_provider_result(domain: str, mx_hosts: list[dict] | None = None) -> SmtpResult:
    if is_accept_all_provider(domain, mx_hosts):
        return _untestable(
            "unknown",
            (
                f"{domain} is hosted on a mail platform that accepts every recipient "
                "during the SMTP handshake and bounces unknown users later, so a "
                "mailbox check cannot tell real and fake addresses apart. Syntax, "
                "domain and MX were verified."
            ),
            "not_probed",
        )
    return _untestable(
        "unknown",
        (
            f"{domain} is a major mailbox provider that blocks SMTP recipient probes. "
            "Syntax, domain and MX were verified; the individual inbox cannot be "
            "confirmed without sending mail."
        ),
        "not_probed",
    )


def probe_mailbox(email: str, mx_hosts: list[dict]) -> SmtpResult:
    settings = get_settings()
    if not settings.smtp_check_enabled:
        return _untestable("skipped", "SMTP checks disabled by configuration", "not_probed")

    if not mx_hosts:
        return _untestable("unknown", "No MX hosts available for SMTP probe")

    domain = ""
    if "@" in email:
        domain = email.rsplit("@", 1)[-1].strip().lower()

    # Gmail/Outlook reject probes from most IPs; Yahoo/AOL accept everything.
    if skip_probe_for(domain, mx_hosts):
        return major_provider_result(domain, mx_hosts)

    cache_key = f"{email.lower()}|{','.join(str(mx.get('host') or '') for mx in mx_hosts)}"
    with _smtp_cache_lock:
        cached = _smtp_cache.get(cache_key)
        if cached:
            cached_at, cached_result = cached
            if time.monotonic() - cached_at < _SMTP_CACHE_TTL_SECONDS:
                _smtp_cache.move_to_end(cache_key)
                return cached_result
            _smtp_cache.pop(cache_key, None)

    timeout = settings.smtp_timeout_seconds
    attempts = 0
    last: SmtpResult = _untestable("unknown", "SMTP probe could not be completed")

    for mx in mx_hosts:
        if attempts >= settings.smtp_max_mx_attempts:
            break
        host = mx.get("host")
        if not host:
            continue
        if is_host_dead(host):
            last = _untestable(
                "blocked", f"SMTP host {host} did not answer on port 25 recently"
            )
            continue
        attempts += 1
        result = _probe_host(host, email, timeout)
        if result.status in {"accepted", "rejected"}:
            if result.confident:
                with _smtp_cache_lock:
                    _smtp_cache[cache_key] = (time.monotonic(), result)
                    _smtp_cache.move_to_end(cache_key)
                    while len(_smtp_cache) > _SMTP_CACHE_MAX_ENTRIES:
                        _smtp_cache.popitem(last=False)
            return result
        last = result
        if result.status == "blocked":
            return result

    return last


_REJECT_REASONS = {
    "mailbox_unknown": "mailbox does not exist",
    "mailbox_disabled": "mailbox is disabled",
    "mailbox_full": "mailbox is full and cannot receive mail",
}


def classify_rcpt_response(host: str, code: int, message: bytes | str) -> SmtpResult:
    text = message.decode(errors="ignore") if isinstance(message, bytes) else str(message)
    snippet = " ".join(text.split())[:160]

    if 200 <= code < 300:
        return SmtpResult(
            status="accepted",
            reason=f"SMTP recipient accepted by {host}",
            confident=True,
        )

    if code >= 500:
        kind = classify_smtp_reject_text(f"{code} {text}")
        host_phrases = HOST_MAILBOX_UNKNOWN_PHRASES.get(mx_provider_key(host), ())
        if kind == "policy" and any(p in text.lower() for p in host_phrases):
            kind = "mailbox_unknown"
        if kind in _REJECT_REASONS:
            return SmtpResult(
                status="rejected",
                reason=f"Mail server {host} says the {_REJECT_REASONS[kind]} (code {code}): {snippet}",
                confident=True,
                kind=kind,
            )
        if kind == "policy":
            return SmtpResult(
                status="unknown",
                reason=(
                    f"Mail server {host} refused the check for policy/anti-abuse reasons "
                    f"(code {code}); this is not evidence about the mailbox: {snippet}"
                ),
                confident=False,
                testable=False,
                kind="antispam",
            )
        return SmtpResult(
            status="unknown",
            reason=(
                f"Ambiguous rejection from {host} (code {code}); cannot confidently "
                f"say the mailbox is invalid: {snippet}"
            ),
            confident=False,
        )

    if 400 <= code < 500:
        return SmtpResult(
            status="unknown",
            reason=f"Temporary response from {host} (code {code}), e.g. greylisting: {snippet}",
            confident=False,
            retryable=True,
            kind="greylisted",
        )

    return SmtpResult(
        status="unknown",
        reason=f"Inconclusive SMTP response from {host} (code {code})",
        confident=False,
    )


def _rcpt_address(email: str) -> str:
    """The address as sent in RCPT TO: an international domain in its ASCII (punycode) form."""
    local, _, domain = email.rpartition("@")
    if domain.isascii():
        return email
    try:
        return f"{local}@{idna.encode(domain, uts46=True).decode('ascii')}"
    except idna.IDNAError:
        return email


def _needs_smtputf8(email: str) -> bool:
    """A mailbox name with non-ASCII letters (josé@...) can only be sent with SMTPUTF8 (RFC 6531)."""
    return not email.rpartition("@")[0].isascii()


def _mail_options(server: smtplib.SMTP, utf8: bool) -> list[str]:
    return ["SMTPUTF8"] if utf8 and server.has_extn("smtputf8") else []


def _no_smtputf8(host: str) -> SmtpResult:
    return SmtpResult(
        status="unknown",
        reason=(
            f"Mail server {host} does not accept international (non-ASCII) mailbox names "
            "(no SMTPUTF8 support), so mail to this address would likely bounce"
        ),
        confident=False,
    )


def _control_accepted(server: smtplib.SMTP, domain: str) -> bool:
    """Does this server, right now, accept a mailbox there that we know exists?"""
    for control in get_settings().control_mailboxes():
        if same_mailbox_provider(control.rsplit("@", 1)[-1], domain):
            code, _ = server.rcpt(control)
            return 200 <= code < 300
    return False


def ask_mailbox(server: smtplib.SMTP, host: str, email: str) -> tuple[int, SmtpResult]:
    """RCPT TO one address; returns (reply code, what it says about the mailbox).

    Outlook.com and GMX use one wording ("mailbox unavailable") both for a missing
    mailbox and for refusing us. If the same session accepts a mailbox we own there
    (SMTP_CONTROL_MAILBOXES), we are not being refused: the answer is about the mailbox.
    """
    code, message = server.rcpt(_rcpt_address(email))
    result = classify_rcpt_response(host, code, message)
    if (
        code >= 500
        and result.status == "unknown"
        and result.testable
        and _control_accepted(server, email.rsplit("@", 1)[-1])
    ):
        result = SmtpResult(
            status="rejected",
            reason=f"Mail server {host} refused this mailbox but accepts one known to exist (code {code})",
            confident=True,
            kind="mailbox_unknown",
        )
    return code, result


class _MailFromRejected(Exception):
    def __init__(self, code: int, text: str):
        super().__init__(text)
        self.code = code
        self.text = text


def _open_session(host: str, timeout: float, utf8: bool = False) -> smtplib.SMTP:
    settings = get_settings()
    server = smtplib.SMTP(timeout=timeout, local_hostname=settings.smtp_helo_host)
    try:
        server.connect(host, settings.smtp_port)
        server.ehlo_or_helo_if_needed()
        code, msg = server.mail(settings.smtp_mail_from, _mail_options(server, utf8))
        if code >= 400:
            text = msg.decode(errors="ignore") if isinstance(msg, bytes) else str(msg)
            raise _MailFromRejected(code, text[:100])
        return server
    except BaseException:
        _close_quietly(server)
        raise


def _close_quietly(server: smtplib.SMTP | None) -> None:
    if server is None:
        return
    try:
        server.quit()
    except Exception:  # noqa: BLE001
        try:
            server.close()
        except Exception:  # noqa: BLE001
            pass


def _connection_failure(
    host: str, exc: BaseException, *, at_open: bool = False
) -> SmtpResult | None:
    """Map connection-level errors. Returns None if not a connection failure.

    ``at_open``: the failure happened before a usable session existed (no
    banner / EHLO). Such hosts are marked dead so other addresses don't wait
    for the same timeout again.
    """
    if isinstance(exc, smtplib.SMTPServerDisconnected) and (
        at_open or "timed out" in str(exc).lower()
    ):
        mark_host_dead(host)
        if "timed out" in str(exc).lower():
            return _untestable("timeout", f"SMTP server {host} did not send a greeting in time")
        return _untestable("blocked", f"SMTP server {host} closed the connection immediately")
    if isinstance(exc, (socket.timeout, TimeoutError)):
        mark_host_dead(host)
        return _untestable("timeout", f"SMTP connection to {host} timed out")
    if isinstance(exc, ConnectionRefusedError):
        mark_host_dead(host)
        return _untestable(
            "blocked", f"SMTP connection to {host}:25 refused (port may be blocked)"
        )
    if isinstance(exc, smtplib.SMTPServerDisconnected):
        return _untestable("unknown", f"SMTP server {host} disconnected unexpectedly")
    if isinstance(exc, OSError):
        err = str(exc).lower()
        mark_host_dead(host)
        if "10060" in err or "10061" in err or "timed out" in err or "refused" in err:
            return _untestable(
                "blocked", "Outbound SMTP (port 25) appears blocked on this network"
            )
        return _untestable("unknown", f"SMTP network error contacting {host}")
    return None


def _probe_host(host: str, email: str, timeout: int) -> SmtpResult:
    server: smtplib.SMTP | None = None
    try:
        utf8 = _needs_smtputf8(email)
        server = _open_session(host, timeout, utf8)
        if utf8 and server.command_encoding != "utf-8":
            return _no_smtputf8(host)
        return ask_mailbox(server, host, email)[1]
    except _MailFromRejected as exc:
        return _untestable(
            "unknown",
            f"SMTP MAIL FROM rejected by {host} (code {exc.code}): {exc.text}",
            "antispam",
        )
    except smtplib.SMTPResponseException as exc:
        return classify_rcpt_response(host, int(exc.smtp_code), exc.smtp_error)
    except Exception as exc:  # noqa: BLE001
        mapped = _connection_failure(host, exc, at_open=server is None)
        if mapped is not None:
            return mapped
        return _untestable("unknown", f"SMTP probe to {host} failed unexpectedly")
    finally:
        _close_quietly(server)


_UNLIKELY_SALT = secrets.token_hex(16)


def generate_unlikely_local_part(domain: str = "", attempt: int = 0) -> str:
    """A mailbox name that cannot exist. The same one per domain while the app runs:
    a greylisting server only answers when the same recipient is tried again."""
    digest = hashlib.sha256(f"{_UNLIKELY_SALT}|{domain.lower()}|{attempt}".encode()).hexdigest()
    return f"vm-probe-{digest[:16]}"


# ---------------------------------------------------------------------------
# Bulk: one session, many recipients
# ---------------------------------------------------------------------------


class SmtpCircuitBreaker:
    """Detects 'outbound port 25 is blocked on this host' early.

    Cloud providers (AWS, Azure, GCP, many PaaS) block port 25 by default. If
    ``threshold`` connection attempts fail, *none* has ever succeeded, and at
    least ``min_window`` seconds have passed since the first attempt (so slow
    but healthy servers get a chance to answer), every further attempt would
    just burn a timeout — the job stops probing. A later success re-opens it.
    """

    def __init__(self, threshold: int, min_window: float | None = None):
        self.threshold = max(1, threshold)
        if min_window is None:
            min_window = float(get_settings().smtp_timeout_seconds) + 1.0
        self.min_window = max(0.0, min_window)
        self._lock = threading.Lock()
        self._failures = 0
        self._successes = 0
        self._first_attempt: float | None = None

    def record(self, success: bool) -> None:
        with self._lock:
            if self._first_attempt is None:
                self._first_attempt = time.monotonic()
            if success:
                self._successes += 1
            else:
                self._failures += 1

    @property
    def tripped(self) -> bool:
        with self._lock:
            if self._successes or self._failures < self.threshold:
                return False
            if self._first_attempt is None:
                return False
            return time.monotonic() - self._first_attempt >= self.min_window


class _ProviderLimiter:
    """Caps concurrent SMTP sessions per mail provider (google.com, outlook.com…).

    Thousands of business domains are hosted on the same few providers; without
    this, one bulk job could open 100+ parallel connections to Microsoft and get
    the server IP blocked.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sems: dict[tuple[str, int], threading.BoundedSemaphore] = {}

    def acquire(self, provider: str, out_of_time: Callable[[], bool]) -> threading.BoundedSemaphore | None:
        limit = max(1, get_settings().bulk_smtp_max_sessions_per_mx_provider)
        with self._lock:
            sem = self._sems.get((provider, limit))
            if sem is None:
                sem = threading.BoundedSemaphore(limit)
                self._sems[(provider, limit)] = sem
        while not sem.acquire(timeout=0.5):
            if out_of_time():
                return None
        return sem


_provider_limiter = _ProviderLimiter()


@dataclass
class DomainSessionResult:
    catch_all: bool | None = None
    catch_all_reason: str | None = None
    results: dict[str, SmtpResult] = field(default_factory=dict)
    connections: int = 0
    rcpts: int = 0


def probe_domain_session(
    domain: str,
    mx_hosts: list[dict],
    emails: list[str],
    *,
    deadline: float | None = None,
    should_stop: Callable[[], bool] | None = None,
    breaker: SmtpCircuitBreaker | None = None,
    check_catch_all: bool = True,
    max_reconnects: int = 3,
) -> DomainSessionResult:
    """Probe many mailboxes on one domain over as few SMTP connections as possible.

    Always returns a result for every address in ``emails``.
    """
    settings = get_settings()
    out = DomainSessionResult()
    pending: deque[str] = deque(emails)

    def finish_all(result: SmtpResult) -> DomainSessionResult:
        while pending:
            out.results[pending.popleft()] = result
        return out

    if not settings.smtp_check_enabled:
        return finish_all(
            _untestable("skipped", "SMTP checks disabled by configuration", "not_probed")
        )
    if skip_probe_for(domain, mx_hosts):
        return finish_all(major_provider_result(domain, mx_hosts))

    hosts = [str(mx.get("host")) for mx in mx_hosts if mx.get("host")]
    hosts = hosts[: max(1, settings.smtp_max_mx_attempts)]
    if not hosts:
        return finish_all(_untestable("unknown", "No MX hosts available for SMTP probe"))

    timeout = settings.smtp_timeout_seconds
    per_txn = max(1, settings.bulk_smtp_rcpts_per_transaction)
    server: smtplib.SMTP | None = None
    host = ""
    host_index = 0
    reconnects = 0
    rcpts_in_txn = 0
    catch_all_pending = check_catch_all
    utf8 = any(_needs_smtputf8(e) for e in emails)
    last_failure: SmtpResult = _untestable("blocked", "No SMTP host for this domain answered")

    def out_of_time() -> bool:
        if should_stop is not None and should_stop():
            return True
        return deadline is not None and time.monotonic() >= deadline

    slot = _provider_limiter.acquire(mx_provider_key(hosts[0]), out_of_time)
    if slot is None:
        return finish_all(
            _untestable(
                "skipped",
                "SMTP probe not run: bulk time budget reached before this address",
                "budget",
            )
        )
    try:
        while pending:
            if out_of_time():
                return finish_all(
                    _untestable(
                        "skipped",
                        "SMTP probe not run: bulk time budget reached before this address",
                        "budget",
                    )
                )
            if breaker is not None and breaker.tripped:
                return finish_all(
                    _untestable(
                        "blocked",
                        "Outbound SMTP (port 25) appears blocked on this server; "
                        "mailbox probing disabled for this job",
                    )
                )

            # (Re)connect when needed
            if server is None:
                if reconnects > max_reconnects:
                    return finish_all(last_failure)
                while host_index < len(hosts) and is_host_dead(hosts[host_index]):
                    host_index += 1
                if host_index >= len(hosts):
                    return finish_all(last_failure)
                host = hosts[host_index]
                try:
                    server = _open_session(host, timeout, utf8)
                    out.connections += 1
                    rcpts_in_txn = 0
                    if breaker is not None:
                        breaker.record(True)
                except _MailFromRejected as exc:
                    if breaker is not None:
                        breaker.record(True)  # server answered; port 25 works
                    return finish_all(
                        _untestable(
                            "unknown",
                            f"SMTP MAIL FROM rejected by {host} (code {exc.code}): {exc.text}",
                            "antispam",
                        )
                    )
                except smtplib.SMTPResponseException as exc:
                    # Server answered (e.g. 554 at banner): port 25 works, we are refused
                    if breaker is not None:
                        breaker.record(True)
                    return finish_all(
                        _untestable(
                            "unknown",
                            f"SMTP server {host} refused the session "
                            f"(code {exc.smtp_code}); mailbox not probed",
                            "antispam",
                        )
                    )
                except Exception as exc:  # noqa: BLE001
                    if breaker is not None:
                        breaker.record(False)
                    mapped = _connection_failure(host, exc, at_open=True) or _untestable(
                        "unknown", f"SMTP probe to {host} failed unexpectedly"
                    )
                    last_failure = mapped
                    host_index += 1
                    reconnects += 1
                    continue

            try:
                if rcpts_in_txn >= per_txn:
                    server.rset()
                    code, msg = server.mail(settings.smtp_mail_from, _mail_options(server, utf8))
                    if code >= 400:
                        raise smtplib.SMTPServerDisconnected("MAIL FROM refused after RSET")
                    rcpts_in_txn = 0

                if catch_all_pending:
                    # Accepting one made-up mailbox may be a glitch: it takes two
                    for attempt in (0, 1):
                        code, probe = ask_mailbox(
                            server, host, f"{generate_unlikely_local_part(domain, attempt)}@{domain}"
                        )
                        rcpts_in_txn += 1
                        out.rcpts += 1
                        if code == 421:
                            raise smtplib.SMTPServerDisconnected("421 during catch-all probe")
                        if probe.status != "accepted":
                            break
                    catch_all_pending = False
                    if attempt == 1 and probe.status == "rejected":
                        out.catch_all_reason = (
                            "Catch-all probe inconclusive: one made-up recipient accepted, another rejected"
                        )
                    elif attempt == 1:
                        out.catch_all = True
                        out.catch_all_reason = (
                            "Domain accepted a deliberately unlikely recipient (possible catch-all)"
                        )
                        # Every address will be "accepted"; probing them proves nothing.
                        return finish_all(
                            SmtpResult(
                                status="unknown",
                                reason=(
                                    "Domain accepted a deliberately unlikely recipient; "
                                    "this does not confirm the requested mailbox exists"
                                ),
                                confident=False,
                            )
                        )
                    if probe.status == "rejected":
                        out.catch_all = False
                        out.catch_all_reason = (
                            "Domain rejected an unlikely recipient (not behaving as catch-all)"
                        )
                    else:
                        out.catch_all = None
                        out.catch_all_reason = (
                            f"Catch-all probe inconclusive: {probe.reason or probe.status}"
                        )
                    continue

                email = pending[0]
                if _needs_smtputf8(email) and server.command_encoding != "utf-8":
                    out.results[pending.popleft()] = _no_smtputf8(host)
                    continue
                code, result = ask_mailbox(server, host, email)
                rcpts_in_txn += 1
                out.rcpts += 1
                if code == 421:
                    # Server is closing the channel (rate limit). Reconnect and retry.
                    raise smtplib.SMTPServerDisconnected("421 service closing")
                out.results[email] = result
                pending.popleft()
                # Big providers close the connection every ~100 recipients. As long as
                # each one gets answers, keep going: only give up when nothing moves.
                reconnects = 0
            except (smtplib.SMTPServerDisconnected, smtplib.SMTPResponseException, OSError) as exc:
                _close_quietly(server)
                server = None
                reconnects += 1
                last_failure = _untestable(
                    "unknown", f"SMTP session with {host} ended early ({type(exc).__name__})"
                )
                time.sleep(min(2.0, 0.25 * reconnects))
        return out
    finally:
        _close_quietly(server)
        slot.release()
