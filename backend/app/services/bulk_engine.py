"""High-throughput bulk validation engine.

Why the old pipeline was slow (≈85 min for 50k rows):
  * every address opened its own SMTP connection (TCP + banner + EHLO + MAIL FROM)
  * an MX host that never answers on port 25 cost a full timeout *per address*
    (and up to 3 MX hosts per address), so blocked/black-holed hosts dominated
  * DNS context was only shared for domains with ≥ 20 rows
  * typo detection ran pure-Python edit distance for every row (≈2 ms CPU each)

This engine:
  1. checks syntax once per row
  2. resolves DNS/MX once per *unique domain*, in parallel
  3. finalizes everything that needs no SMTP immediately (bad syntax/domain,
     no MX, disposable, role, major providers that block probing)
  4. probes the remaining domains with one SMTP session per domain chunk
     (many RCPT TO per connection), a dead-host cache, a port-25 circuit
     breaker and a hard time budget, so the whole job finishes in bounded time.

Results are yielded in batches as soon as they are ready so the caller can
persist and report progress continuously.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field

from app.config import Settings, get_settings
from app.services import delivery_history
from app.services.catchall_check import CatchAllResult
from app.services.disposable_check import disposable_mx_provider, is_disposable_domain
from app.services.dns_check import DnsResult, check_dns_mx
from app.services.address_rules import EMPTY_RULES, UserRules, apply_rules, match_rule
from app.services.provider_policy import mx_provider_key
from app.services.role_check import toxic_kind
from app.services.smtp_check import (
    DomainSessionResult,
    SmtpCircuitBreaker,
    SmtpResult,
    major_provider_result,
    probe_domain_session,
    skip_probe_for,
)
from app.services.syntax_check import SyntaxResult, check_syntax
from app.services.validator import ValidationResult, validate_email_address

logger = logging.getLogger("vali-mail.bulk")

Batch = list[tuple[int, ValidationResult]]

_TRANSIENT_DNS_MARKERS = ("timed out", "inconclusive", "failed", "nameserver")
GREYLIST_SECOND_RETRY_SECONDS = 210


@dataclass
class EngineStats:
    total: int = 0
    unique_domains: int = 0
    smtp_domains: int = 0
    smtp_addresses: int = 0
    smtp_sessions: int = 0
    smtp_connections: int = 0
    smtp_rcpts: int = 0
    smtp_budget_exhausted: bool = False
    smtp_port_blocked: bool = False
    greylist_retried: int = 0
    phase: str = "queued"
    phase_times: dict[str, float] = field(default_factory=dict)


def _is_transient_dns(result: DnsResult) -> bool:
    text = f"{result.domain_reason or ''} {result.mx_reason or ''}".lower()
    return any(marker in text for marker in _TRANSIENT_DNS_MARKERS) and "nxdomain" not in text


class BulkEngine:
    def __init__(
        self,
        *,
        settings: Settings | None = None,
        should_stop: Callable[[], bool] | None = None,
        started_at: float | None = None,
        rules: UserRules = EMPTY_RULES,
        history: dict[str, str] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.rules = rules
        self.history = history or {}
        self._external_stop = should_stop
        self._stop_event = threading.Event()
        self.started_at = started_at or time.monotonic()
        self.stats = EngineStats()

    # -- control ---------------------------------------------------------
    def stop(self) -> None:
        self._stop_event.set()

    def stopped(self) -> bool:
        if self._stop_event.is_set():
            return True
        if self._external_stop is not None and self._external_stop():
            self._stop_event.set()
            return True
        return False

    def _set_phase(self, phase: str) -> None:
        self.stats.phase = phase
        self.stats.phase_times[phase] = round(time.monotonic() - self.started_at, 2)

    # -- main entry ------------------------------------------------------
    def run(self, emails: list[str]) -> Iterator[Batch]:
        for batch in self._run(emails):
            for _, result in batch:
                if self.history:
                    delivery_history.apply(result, self.history)
                if self.rules:
                    apply_rules(result, self.rules)
            yield batch

    def _run(self, emails: list[str]) -> Iterator[Batch]:
        s = self.settings
        self.stats.total = len(emails)
        self._set_phase("syntax")

        # 1) syntax ------------------------------------------------------
        by_domain: dict[str, list[tuple[int, str, SyntaxResult]]] = defaultdict(list)
        invalid: Batch = []
        for idx, email in enumerate(emails):
            syntax = check_syntax(email)
            if not syntax.passed or not syntax.domain:
                invalid.append((idx, validate_email_address(email, prechecked_syntax=syntax)))
                if len(invalid) >= 1000:
                    yield invalid
                    invalid = []
                continue
            domain = syntax.domain.lower().rstrip(".")
            by_domain[domain].append((idx, email, syntax))
        if invalid:
            yield invalid
        self.stats.unique_domains = len(by_domain)

        if self.stopped():
            return

        # 2) DNS once per unique domain, finalize non-SMTP rows -----------
        self._set_phase("dns")
        dns_results: dict[str, DnsResult] = {}
        smtp_work: dict[str, list[tuple[int, str, SyntaxResult]]] = {}

        with ThreadPoolExecutor(
            max_workers=max(1, s.bulk_dns_concurrency), thread_name_prefix="bulk-dns"
        ) as pool:
            futures: dict[Future, str] = {
                pool.submit(check_dns_mx, domain): domain for domain in by_domain
            }
            retry: list[str] = []
            pending_batch: Batch = []
            for future in _as_completed(futures):
                domain = futures[future]
                try:
                    dns = future.result()
                except Exception:  # noqa: BLE001
                    dns = DnsResult(
                        domain_ok=False,
                        mx_ok=False,
                        domain_reason="DNS lookup failed: internal error",
                        mx_reason="MX lookup could not be completed",
                    )
                if _is_transient_dns(dns):
                    retry.append(domain)
                    continue
                dns_results[domain] = dns
                pending_batch.extend(self._route_domain(domain, dns, by_domain[domain], smtp_work))
                if len(pending_batch) >= 500:
                    yield pending_batch
                    pending_batch = []
                if self.stopped():
                    return

            # One retry for transient DNS failures (timeouts, SERVFAIL)
            if retry:
                for domain, dns in zip(retry, pool.map(check_dns_mx, retry)):
                    dns_results[domain] = dns
                    pending_batch.extend(
                        self._route_domain(domain, dns, by_domain[domain], smtp_work)
                    )
            if pending_batch:
                yield pending_batch

        if self.stopped() or not smtp_work:
            self._set_phase("done")
            return

        # 3) SMTP: one session per domain chunk ----------------------------
        self._set_phase("smtp")
        deadline = self.started_at + max(1, s.bulk_smtp_time_budget_seconds)
        breaker = SmtpCircuitBreaker(s.bulk_smtp_circuit_breaker_failures)
        tasks = self._plan_smtp_tasks(smtp_work)
        self.stats.smtp_domains = len(smtp_work)
        self.stats.smtp_addresses = sum(len(v) for v in smtp_work.values())
        self.stats.smtp_sessions = len(tasks)

        # Each mail provider (google.com, outlook.com, …) gets at most its session cap in
        # flight. Queuing more would park pool threads waiting for a provider slot and
        # starve every other domain until the busiest provider is done.
        queues: dict[str, deque] = defaultdict(deque)
        for domain, chunk in tasks:
            queues[mx_provider_key(dns_results[domain].hosts[0]["host"])].append((domain, chunk))
        per_provider = max(1, s.bulk_smtp_max_sessions_per_mx_provider)
        in_flight: dict[str, int] = defaultdict(int)

        with ThreadPoolExecutor(
            max_workers=max(1, s.bulk_smtp_concurrency), thread_name_prefix="bulk-smtp"
        ) as pool:
            futures2: dict[Future, tuple[str, list[tuple[int, str, SyntaxResult]], str]] = {}

            def submit_ready() -> None:
                for provider, queue in list(queues.items()):
                    if not queue:
                        del queues[provider]  # keeps this loop short on lists with many domains
                        continue
                    while queue and in_flight[provider] < per_provider:
                        domain, chunk = queue.popleft()
                        fut = pool.submit(
                            probe_domain_session,
                            domain,
                            dns_results[domain].hosts,
                            [item[2].normalized_email or item[1] for item in chunk],
                            deadline=deadline,
                            should_stop=self.stopped,
                            breaker=breaker,
                        )
                        futures2[fut] = (domain, chunk, provider)
                        in_flight[provider] += 1

            submit_ready()

            # Greylisted (4xx) addresses are held back for one retry later
            retry: dict[str, list[tuple[int, str, SyntaxResult, SmtpResult, CatchAllResult]]] = (
                defaultdict(list)
            )
            first_greylist_at: float | None = None

            while futures2:
                done, _ = wait(futures2, timeout=1.0, return_when=FIRST_COMPLETED)
                if not done:
                    continue
                future = next(iter(done))
                domain, chunk, provider = futures2.pop(future)
                in_flight[provider] -= 1
                submit_ready()
                try:
                    session: DomainSessionResult = future.result()
                except Exception:  # noqa: BLE001
                    logger.exception("SMTP session for %s crashed", domain)
                    session = DomainSessionResult()
                self.stats.smtp_connections += session.connections
                self.stats.smtp_rcpts += session.rcpts
                catch_all = CatchAllResult(
                    value=session.catch_all,
                    reason=session.catch_all_reason
                    or "Catch-all probe not available for this domain",
                )
                batch: Batch = []
                for idx, email, syntax in chunk:
                    key = syntax.normalized_email or email
                    smtp = session.results.get(key) or SmtpResult(
                        status="unknown",
                        reason="SMTP probe produced no answer for this address",
                        testable=False,
                        kind="connection",
                    )
                    if smtp.retryable:
                        retry[domain].append((idx, email, syntax, smtp, catch_all))
                        if first_greylist_at is None:
                            first_greylist_at = time.monotonic()
                        continue
                    batch.append((idx, self._final(email, dns_results[domain], catch_all, smtp, syntax)))
                if batch:
                    yield batch

            if retry:
                yield from self._retry_greylisted(
                    retry, dns_results, first_greylist_at, deadline, breaker, pool
                )

        self.stats.smtp_port_blocked = breaker.tripped
        self.stats.smtp_budget_exhausted = time.monotonic() >= deadline
        if breaker.tripped:
            logger.warning(
                "Outbound SMTP port %s looks blocked on this host; mailbox probing was "
                "disabled for this job. Run the API on a host that allows port 25 for "
                "mailbox-level confirmation.",
                s.smtp_port,
            )
        self._set_phase("done")

    # -- helpers ---------------------------------------------------------
    @staticmethod
    def _final(email, dns, catch_all, smtp, syntax) -> ValidationResult:
        return validate_email_address(
            email,
            include_domain_age=False,
            dns_result=dns,
            prechecked_catch_all=catch_all,
            prechecked_smtp=smtp,
            prechecked_syntax=syntax,
        )

    def _retry_greylisted(self, retry, dns_results, first_at, deadline, breaker, pool) -> Iterator[Batch]:
        """Greylisting servers accept the same recipient after a delay (often 5 minutes)."""
        delay = max(0, self.settings.bulk_greylist_retry_delay_seconds)
        first_at = first_at or time.monotonic()
        for wake in (first_at + delay, first_at + delay + GREYLIST_SECOND_RETRY_SECONDS):
            # Need the delay plus ~30 s of probing inside the budget, else give up
            if not retry or delay == 0 or wake + 30 >= deadline or breaker.tripped:
                break
            self._set_phase("greylist_retry")
            while time.monotonic() < wake and not self.stopped():
                time.sleep(min(1.0, max(0.0, wake - time.monotonic())))
            if self.stopped():
                break
            futures: dict[Future, str] = {
                pool.submit(
                    probe_domain_session,
                    domain,
                    dns_results[domain].hosts,
                    [it[2].normalized_email or it[1] for it in items],
                    deadline=deadline,
                    should_stop=self.stopped,
                    breaker=breaker,
                    # The catch-all test was usually greylisted too
                    check_catch_all=any(it[4].value is None for it in items),
                ): domain
                for domain, items in retry.items()
            }
            for future in _as_completed(futures):
                domain = futures[future]
                try:
                    session = future.result()
                except Exception:  # noqa: BLE001
                    logger.exception("Greylist retry for %s crashed", domain)
                    continue
                batch: Batch = []
                waiting = []
                for idx, email, syntax, smtp, catch_all in retry[domain]:
                    again = session.results.get(syntax.normalized_email or email)
                    if again is not None:
                        smtp = again
                        self.stats.greylist_retried += 1
                    if session.catch_all is not None:
                        catch_all = CatchAllResult(session.catch_all, session.catch_all_reason)
                    if smtp.retryable:
                        waiting.append((idx, email, syntax, smtp, catch_all))
                        continue
                    batch.append((idx, self._final(email, dns_results[domain], catch_all, smtp, syntax)))
                if waiting:
                    retry[domain] = waiting
                else:
                    del retry[domain]
                yield batch
        for domain, items in retry.items():
            yield [
                (idx, self._final(email, dns_results[domain], catch_all, smtp, syntax))
                for idx, email, syntax, smtp, catch_all in items
            ]

    def _route_domain(
        self,
        domain: str,
        dns: DnsResult,
        items: list[tuple[int, str, SyntaxResult]],
        smtp_work: dict[str, list[tuple[int, str, SyntaxResult]]],
    ) -> Batch:
        """Finalize rows that need no SMTP; queue the rest for probing."""
        s = self.settings
        ready: Batch = []
        disposable = is_disposable_domain(domain) or disposable_mx_provider(dns.hosts) is not None
        major = skip_probe_for(domain, dns.hosts)
        needs_smtp: list[tuple[int, str, SyntaxResult]] = []

        for idx, email, syntax in items:
            if not (dns.mx_ok and dns.hosts):
                smtp = None
            elif disposable or toxic_kind(syntax.local_part):
                smtp = None  # validator skips SMTP for these
            elif self.rules and match_rule(self.rules, syntax.normalized_email or email):
                smtp = SmtpResult(
                    status="skipped",
                    reason="Decided by your allow / block list",
                    testable=False,
                    kind="not_probed",
                )
            elif major:
                smtp = major_provider_result(domain, dns.hosts)
            elif not s.smtp_check_enabled:
                smtp = SmtpResult(
                    status="skipped",
                    reason="SMTP checks disabled by configuration",
                    testable=False,
                    kind="not_probed",
                )
            else:
                needs_smtp.append((idx, email, syntax))
                continue
            ready.append(
                (
                    idx,
                    validate_email_address(
                        email,
                        include_domain_age=False,
                        dns_result=dns,
                        prechecked_smtp=smtp,
                        prechecked_catch_all=CatchAllResult(
                            value=None,
                            reason="Catch-all probe not run for this address",
                        )
                        if smtp is not None
                        else None,
                        prechecked_syntax=syntax,
                    ),
                )
            )
        if needs_smtp:
            smtp_work[domain] = needs_smtp
        return ready

    def _plan_smtp_tasks(
        self, smtp_work: dict[str, list[tuple[int, str, SyntaxResult]]]
    ) -> list[tuple[str, list[tuple[int, str, SyntaxResult]]]]:
        """Split each domain into ≤ N parallel session chunks; biggest first."""
        s = self.settings
        per_domain = max(1, s.bulk_smtp_sessions_per_domain)
        min_chunk = 30  # not worth a second connection for fewer recipients
        tasks: list[tuple[str, list[tuple[int, str, SyntaxResult]]]] = []
        for domain, items in smtp_work.items():
            # A big provider you opted in to (Gmail…) can hold most of a list: use its full cap
            cap = s.bulk_smtp_max_sessions_per_mx_provider if domain in s.probe_major_providers() else per_domain
            sessions = min(max(1, cap), max(1, math.ceil(len(items) / min_chunk)))
            for k in range(sessions):
                chunk = items[k::sessions]
                if chunk:
                    tasks.append((domain, chunk))
        tasks.sort(key=lambda t: len(t[1]), reverse=True)
        return tasks


def _as_completed(futures: dict[Future, object]) -> Iterator[Future]:
    pending = set(futures)
    while pending:
        done, pending = wait(pending, timeout=1.0, return_when=FIRST_COMPLETED)
        yield from done
