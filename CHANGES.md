# Vali-Mail — bulk validation overhaul

## What was wrong

| Problem | Root cause |
|---|---|
| 50k rows took ~85 min (one earlier run managed 0.2 rows/s) | Every address opened its **own SMTP connection** (TCP + banner + EHLO + MAIL FROM). An MX host that never answers on port 25 cost a **5 s timeout per address, up to 3 hosts each**, and that result was never remembered. DNS context was only shared for domains with ≥ 20 rows. Typo detection ran pure-Python edit distance on **every row** (~2 ms CPU each, ~110 s of CPU per 50k, plus heavy contention for the 40 worker threads). |
| The result sheet had **0 valid** rows | Scoring only allowed `valid` when the mail server *confirmed* the mailbox. Gmail, Yahoo, Outlook, iCloud, Proton etc. block mailbox probes (and most cloud servers block port 25), so every one of those became `unknown`. |
| Jobs lost on restart / deploy | Jobs ran in FastAPI `BackgroundTasks`; a restart left them `running` forever. `fly.toml` also auto-stopped the machine mid-job and kept results off the volume. |
| Refreshing `/bulk` sent users to `/services` | The service-access guard rendered before the user's grants loaded. |

## What changed

**Bulk engine** (`app/services/bulk_engine.py`)
1. Syntax once per row → DNS/MX once per *unique domain* (64 parallel, one retry for timeouts).
2. Rows that need no SMTP are finished immediately (bad syntax/domain, no MX, disposable, role, major providers).
3. Remaining domains: **one SMTP session per domain chunk, many `RCPT TO` per connection** (`app/services/smtp_check.py::probe_domain_session`) with catch-all detection in the same session.
4. **Dead-host cache**: an MX that times out/refuses is skipped for 10 min.
5. **Port-25 circuit breaker**: if no SMTP server ever answers, probing stops for the job instead of burning timeouts.
6. **Hard time budget** (`BULK_SMTP_TIME_BUDGET_SECONDS=900`): anything not probed by then is classified from syntax/DNS/MX, so a job always ends in bounded time.
7. Per-domain typo suggestion is cached; bulk DB rows store a compact payload (the full detail is in the result file).

**Classification** (`app/services/scoring.py`)
- `valid` + `confidence=high` — mail server accepted this exact mailbox; domain not catch-all.
- `valid` + `confidence=medium` — syntax, domain, MX verified; not disposable/role/catch-all; the mailbox itself can't be probed (provider blocks it, or port 25 blocked). This is how commercial validators classify Gmail/Outlook addresses. Set `VALID_REQUIRES_SMTP_CONFIRMATION=true` for the old strict behaviour.
- `risky` — disposable, role inbox, catch-all, likely typo (`gmal.com` → suggestion in `did_you_mean`).
- `invalid` — bad syntax, NXDOMAIN, no MX, mailbox confidently rejected.
- `unknown` — a server answered ambiguously (greylisting, ambiguous 5xx).

**Results**
- CSV now leads with `email, status, confidence, score, …` and keeps upload order.
- `GET /api/v1/bulk/{id}/download?status=valid|risky|invalid|unknown` — filtered CSV.
- `GET /api/v1/bulk/{id}/download?format=xlsx` — Excel workbook: Summary, All results, Valid, Risky, Invalid, Unknown tabs.
- `GET /api/v1/bulk/{id}/preview` — rows for the in-app table; `GET /api/v1/bulk` — recent jobs; `POST /api/v1/bulk/{id}/cancel` — cancel (unprocessed rows refunded).
- Status now has `phase`, `elapsed_seconds`, `rows_per_second`, `eta_seconds`, `xlsx_ready`.

**Uploads**: CSV/TXT/XLSX, `,` `;` tab `|` delimiters, headers like "Email Address"/"E-mail"/none, non-UTF-8 files, `Name <a@b.com>` and `mailto:` values.

**Reliability**: job queue (`BULK_MAX_CONCURRENT_JOBS`), automatic resume of interrupted jobs at startup, refunds for failed/cancelled rows, SQLite WAL mode, `STORAGE_DIR` for volumes, `fly.toml` no longer stops the machine mid-job, 10.5k-domain disposable list.

**Frontend** (`BulkVerify.tsx`): phase/elapsed/speed/ETA, cancel, Excel + valid-only + per-status downloads, results table with Valid/Risky/Invalid/Unknown tabs, resumes the running job after reload, recent jobs list, retries polling on network blips.

## Measured (50k end-to-end through the HTTP API, simulated DNS/SMTP)

Run with `python -m tests.load.benchmark_50k <file.csv> [--port25-blocked]` from `backend/`.

| Scenario | Rows | Wall time |
|---|---|---|
| Your `bulk_test_emails_49999.csv` (49,022 unique), SMTP at 80 ms/reply, one tarpit domain at 500 ms/reply | 49,022 | **3.3 min** — 34,507 valid · 4,848 risky · 9,667 invalid · 0 unknown |
| Hard synthetic list: 15,844 unique domains, ~8,000 probed, 30 % of MX hosts silently dropping port 25 | 41,224 | **~5 min** |
| Same list, port 25 blocked everywhere (typical cloud host) | 41,224 | **1.7 min** |

Real-internet times depend on DNS speed and the mail servers on the list; the 15-minute SMTP budget keeps a 50k job under 20 minutes even on slow lists.

## Production note on port 25

Mailbox-level confirmation (`confidence=high`) needs outbound TCP port 25. Most clouds (AWS, Azure, GCP, many PaaS) block it by default — the app still works (circuit breaker trips, clean addresses come back `valid / medium`), but to get confirmations run the API on a host where port 25 is open and set `SMTP_HELO_HOST` / `SMTP_MAIL_FROM` to a domain you own with matching reverse DNS. Probe politely: the defaults cap at 3 sessions per domain.

Run a single API worker (`--workers 1`): bulk jobs run inside the API process.

---

# Round 2 — production hardening (Dec 2026)

**Critical fixes**
- Database migrations only created 2 of 10 tables: a fresh PostgreSQL database could not sign up or log in. New migration `20261204_0003` creates everything and fixes column types (encrypted text was going into `VARCHAR(320)` / `JSONB` columns).
- The app refused nothing in production: default JWT secret, encryption key and admin password `Admin@12345` were accepted. Startup now stops with a clear message if any are left at defaults.
- The admin account was never created on PostgreSQL (seeding ran only in SQLite mode).
- Rate limit could be bypassed by sending a fake `X-Forwarded-For` header; its memory also grew forever.
- Uploaded lists and results were kept forever, and deleting a user left their files on disk.

**Accuracy / anti-blocking**
- Max 10 parallel SMTP sessions per mail provider (Google, Microsoft, Zoho…), across all domains they host.
- Greylisted (4xx) addresses are retried once after 2 minutes.
- `noreply@`, `abuse@`, `spamtrap@`-style addresses flagged (`do_not_mail` / `possible_trap`).
- Catch-all addresses get a 1–10 `catch_all_score`.
- Optional probing of Gmail etc. (`SMTP_PROBE_MAJOR_PROVIDERS`) once your IP is trusted.
- Script to refresh the disposable-domain list: `backend/scripts/update_disposable_domains.py`.

**New features**
- API keys (Settings page; `X-API-Key` header), batch API (200 emails per call), allow/block list, signed job webhooks, ZIP download (one CSV per status), delete job, automatic 30-day data retention.

**Deployment**
- `deploy/hostinger/`: Docker Compose (PostgreSQL + API + Caddy with automatic HTTPS), `setup.sh`, `backup.sh`, `.env.example`.
- API container runs migrations on start, runs as non-root, has a health check.

Tests: 133 automated tests; production-mode run on PostgreSQL 16; browser test of register → API key → allow/block list → 50k bulk → ZIP → delete through a same-origin proxy.

---

# Round 3 — UI overhaul (Dec 2026)

**Broken things fixed**
- Dark mode: API page text and code chips were invisible; History table header was white and email text unreadable; several service pages used fixed light colours.
- Clicking your avatar logged you out instantly; it now opens an account menu (settings, credits, currency, log out).
- Admin console had no log-out button on mobile.
- Login page pre-filled and displayed the default admin email and password to every visitor (now development builds only).
- Mobile navigation was a cramped side-scrolling strip; now a proper menu.
- Credit badges using `bg-[var(--x)]/10` rendered with no colour.
- Verify result grids showed empty grey cells.
- Production build shipped one 764 kB JavaScript file; pages now load on demand (62 kB app + cached vendor chunks).

**One design system everywhere**
- Same page header on every screen (`PageHeader`: eyebrow, title, description, actions), same width.
- One primary button colour (brand orange / teal in dark mode); secondary, ghost and danger variants.
- Semantic colour tokens (`ok`, `bad`, `warn`, `info` + soft backgrounds) replace ~150 hard-coded Tailwind colours, so light and dark mode always match.
- Shared alert, badge, table, card, empty-state and spinner styles; consistent corner radii and active states (nav, tabs, admin sidebar).
- New sign-in / sign-up layout with a brand panel; theme toggle on auth pages.
- Simulated tools (Email Warmup, Inbox Placement) are labelled "Preview"; removed "POC/demo/SQLite on this machine" wording.

Checked: 23 pages × desktop, mobile and dark (73 screenshots), account menu, mobile menu, admin modal, verify result, and a 49,000-row bulk run in the browser — no console errors.
