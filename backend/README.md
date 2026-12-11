# Vali-Mail Backend

FastAPI service that validates email addresses (one at a time, in synchronous batches, or as 50k-row bulk jobs), plus a small suite of deliverability tools (DMARC, SPF/DKIM, DNS blacklists, email finder, engagement scoring). It is multi-user, with JWT sessions, API keys, a credit wallet, per-user service grants and an admin console API. Email addresses are encrypted at rest.

> **Version:** `1.7.0` (`app/config.py`) · **Python:** 3.11+ (Docker image uses 3.12) · **Default port:** 8000 locally, 8080 in containers

---

## Contents

1. [Tech stack](#1-tech-stack)
2. [Directory layout](#2-directory-layout)
3. [Running locally](#3-running-locally)
4. [Configuration](#4-configuration)
5. [Application startup and lifecycle](#5-application-startup-and-lifecycle)
6. [Request pipeline: middleware, errors, CORS](#6-request-pipeline-middleware-errors-cors)
7. [Authentication and authorization](#7-authentication-and-authorization)
8. [Data model](#8-data-model)
9. [API reference](#9-api-reference)
10. [The validation pipeline](#10-the-validation-pipeline)
11. [Scoring and classification](#11-scoring-and-classification)
12. [Bulk engine and job lifecycle](#12-bulk-engine-and-job-lifecycle)
13. [Credits and billing](#13-credits-and-billing)
14. [Deliverability services](#14-deliverability-services)
15. [Privacy, security, retention](#15-privacy-security-retention)
16. [Webhooks (inbound and outbound)](#16-webhooks-inbound-and-outbound)
17. [Database and migrations](#17-database-and-migrations)
18. [Testing](#18-testing)
19. [Deployment](#19-deployment)
20. [Known issues and caveats](#20-known-issues-and-caveats)

---

## 1. Tech stack

| Concern | Library |
|---|---|
| Web framework | FastAPI 0.115, Uvicorn |
| Validation / settings | Pydantic 2, pydantic-settings |
| ORM / DB | SQLAlchemy 2.0, psycopg 3 (PostgreSQL) or SQLite |
| Migrations | Alembic |
| Email syntax | `email-validator` |
| DNS | `dnspython` |
| SMTP probing | stdlib `smtplib` / `socket` |
| Auth | PyJWT (HS256), bcrypt |
| Encryption | `cryptography` (Fernet) |
| Excel I/O | openpyxl |
| HTTP client (webhooks, RDAP) | httpx |
| Tests | pytest, pytest-asyncio |

There is no Redis, Celery or external queue. Bulk jobs run in an in-process thread pool (see [§12](#12-bulk-engine-and-job-lifecycle)).

---

## 2. Directory layout

```
backend/
├── app/
│   ├── main.py            # FastAPI app, lifespan, middleware, exception handlers, /health
│   ├── config.py          # Settings (env vars) + production safety checks
│   ├── database.py        # Engine, SessionLocal, create_all, ad-hoc column upgrades, admin seed
│   ├── models.py          # SQLAlchemy ORM models
│   ├── schemas.py         # Pydantic request/response models
│   ├── deps.py            # Auth dependencies: get_current_user, require_admin, require_service…
│   ├── middleware.py      # Request ID + security headers, in-memory rate limiter
│   ├── api/               # Routers (one file per area)
│   │   ├── responses.py   # shared VerifyResponse builder (verify + scoring)
│   │   ├── auth.py        # register / login / me / logout
│   │   ├── verify.py      # single + batch verification
│   │   ├── bulk.py        # bulk upload, job worker, status, download, preview
│   │   ├── history.py     # paginated verification history
│   │   ├── stats.py       # dashboard metrics
│   │   ├── services.py    # scoring, finder, activity, server-test, dmarc, blacklist
│   │   ├── credits.py     # wallet + ledger
│   │   ├── account.py     # API keys, allow/block rules
│   │   ├── admin.py       # users, sessions, credits, plans, grants, analytics, queries
│   │   └── webhooks.py    # inbound ESP engagement events
│   ├── services/          # Business logic (no FastAPI routing)
│   │   ├── validator.py        # orchestrates a single validation → ValidationResult
│   │   ├── syntax_check.py     # RFC syntax via email-validator
│   │   ├── dns_resolver.py     # shared resolver factory (EDNS0 1232, DNS_NAMESERVERS)
│   │   ├── dns_check.py        # domain + MX lookup; MX hosts must resolve to public IPs; null MX
│   │   ├── smtp_check.py       # RCPT TO probing, session reuse, dead-host cache, circuit breaker
│   │   ├── catchall_check.py   # accept-all detection
│   │   ├── provider_policy.py  # probe-blocking + accept-all providers, SMTP reply classification (RFC 3463)
│   │   ├── disposable_check.py # disposable domain lookup
│   │   ├── role_check.py       # role prefixes + "toxic" local parts
│   │   ├── enrichment.py       # free-mail, typo suggestion, names, provider, domain age
│   │   ├── scoring.py          # deterministic score + status/confidence
│   │   ├── bulk_engine.py      # high-throughput bulk pipeline
│   │   ├── bulk_input.py       # CSV/TXT/XLSX parsing + dedupe
│   │   ├── bulk_results.py     # CSV / XLSX / ZIP result writers
│   │   ├── persistence.py      # save verifications (encrypted) / map to history
│   │   ├── credits.py          # wallet, ledger, plans, packs, refunds
│   │   ├── service_access.py   # service catalog + per-user grants
│   │   ├── address_rules.py    # per-user allow/block lists
│   │   ├── api_keys.py         # vm_live_ keys (hash stored)
│   │   ├── security.py         # bcrypt, JWT
│   │   ├── privacy.py          # Fernet encryption + HMAC blind index
│   │   ├── tenancy.py          # per-user row scoping
│   │   ├── dns_auth.py         # MX / SPF / DKIM / DMARC analysis (RFC-validated)
│   │   ├── dnsbl.py            # IP + domain blocklists with per-list return-code handling
│   │   ├── deliverability.py   # email finder, activity heuristic (re-exports dns_auth/dnsbl)
│   │   ├── activity.py         # engagement events + activity score
│   │   ├── outbound_webhooks.py# signed job-completion callbacks, SSRF guard
│   │   ├── retention.py        # hourly purge of old data
│   │   ├── user_deletion.py    # archive-then-hard-delete users
│   │   ├── account_validation.py # username/email/password rules
│   │   └── users_public.py     # ORM user → UserPublic
│   └── data/
│       ├── disposable_domains.txt  # ~17k domains and mail servers
│       ├── free_email_domains.txt
│       └── role_prefixes.txt
├── alembic/               # migrations (0001 initial, 0002 user plans, 0003 complete schema)
├── scripts/
│   ├── start.sh                    # container entrypoint (alembic upgrade + uvicorn)
│   ├── migrate.sh / migrate.ps1
│   ├── setup_local_postgres.ps1
│   ├── update_disposable_domains.py # refresh the disposable list from three public lists
│   └── sql/init.sql                 # Postgres init used by docker-compose
├── tests/                 # pytest suite (+ tests/load/benchmark_50k.py)
├── uploads/  results/     # bulk files (moved under STORAGE_DIR in production)
├── Dockerfile  fly.toml  Procfile  runtime.txt
└── requirements.txt  alembic.ini  pytest.ini  .env.example
```

**Convention:** routers in `app/api/` do HTTP concerns (auth dependency, debit, response shaping). All logic lives in `app/services/` and is unit-testable without FastAPI.

---

## 3. Running locally

### SQLite (quickest)

```bash
cd backend
python -m venv .venv
source .venv/bin/activate            # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env                 # defaults: SQLite + AUTO_CREATE_SCHEMA=true
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### PostgreSQL

```bash
docker compose up -d                 # from repo root: postgres:16 on :5432
# in backend/.env
DATABASE_URL=postgresql+psycopg://vali_mail:vali_mail_dev@localhost:5432/vali_mail
AUTO_CREATE_SCHEMA=false
python -m alembic upgrade head
python -m uvicorn app.main:app --reload --port 8000
```

| URL | Purpose |
|---|---|
| http://localhost:8000/docs | Swagger UI |
| http://localhost:8000/redoc | ReDoc |
| http://localhost:8000/health | Health + DB probe |

On first start a seed admin is created from `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PASSWORD` (default `admin@example.com` / `Admin@12345`). Admins cannot use product services (see [§7](#7-authentication-and-authorization)). Register a normal user to try verification.

**Corporate network / port 25 blocked:** set `SMTP_CHECK_ENABLED=false`. Syntax, DNS, MX, disposable, role and scoring still work. SMTP and catch-all are reported as skipped. The service never invents a positive SMTP result.

---

## 4. Configuration

All settings come from environment variables (or `backend/.env`), parsed by `Settings` in `app/config.py`. Names are case-insensitive (`DATABASE_URL` → `database_url`).

### Core

| Variable | Default | Notes |
|---|---|---|
| `APP_ENV` | `development` | `production`/`prod` turns on startup safety checks and HTTPS-only callbacks, and drops localhost CORS origins |
| `FRONTEND_ORIGIN` | `http://localhost:5173` | Primary CORS origin |
| `FRONTEND_ORIGINS` | `""` | Extra comma-separated origins |
| `DATABASE_URL` | `sqlite:///./email_validator.db` | Use `postgresql+psycopg://…` in production |
| `AUTO_CREATE_SCHEMA` | `true` | `true` = `create_all` + ad-hoc column upgrades. `false` = Alembic manages the schema |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` / `DB_POOL_TIMEOUT` / `DB_POOL_RECYCLE` | 5 / 10 / 30 / 1800 | Postgres only |
| `STORAGE_DIR` | backend folder | Parent of `uploads/` and `results/`. Set to a persistent volume (`/data`) in production |
| `RATE_LIMIT_PER_MINUTE` | 120 | Per client IP |
| `TRUST_PROXY_HEADERS` | `false` | `true` behind Caddy/Nginx so the rate limiter uses `X-Real-IP` / `X-Forwarded-For` |

### Validation / SMTP

| Variable | Default | Notes |
|---|---|---|
| `SMTP_CHECK_ENABLED` | `true` | Master switch for SMTP + catch-all probing |
| `SMTP_TIMEOUT_SECONDS` | 10 | |
| `DNS_TIMEOUT_SECONDS` | 3 | |
| `DNS_NAMESERVERS` | `""` (system) | Comma-separated resolver IPs for **all** lookups. In production use a local caching resolver (Unbound) on `127.0.0.1` |
| `SPAMHAUS_DQS_KEY` | `""` | Spamhaus DQS key. Public Spamhaus mirrors are non-commercial/low-volume only and refuse public resolvers; a paid service needs DQS. Never shown in responses |
| `SMTP_HELO_HOST` / `SMTP_MAIL_FROM` | `verify.vali-mail.app` / `verify@vali-mail.app` | Use a domain you own with matching PTR, or many servers reject you |
| `SMTP_PORT` | 25 | |
| `SMTP_MAX_MX_ATTEMPTS` | 3 | MX hosts tried per single probe |
| `VALID_REQUIRES_SMTP_CONFIRMATION` | `false` | Strict mode: only SMTP-confirmed mailboxes are `valid` |
| `SMTP_PROBE_MAJOR_PROVIDERS` | `""` | Opt in to probing e.g. `gmail.com,outlook.com` (only from a clean IP with matching PTR). Accept-all providers (Yahoo, AOL, ISPs on Yahoo's MX) are never probed regardless |

### Bulk engine

| Variable | Default | Notes |
|---|---|---|
| `BULK_MAX_ROWS` / `BULK_MAX_FILE_MB` | 50 000 / 25 | Upload limits |
| `FREE_BULK_MAX_ROWS` | 1 000 | Rows per bulk file on the Free plan |
| `MONTHLY_INFRA_COST_USD` | 0 (not set) | Monthly running cost, for "Cost / 1,000 checks" in Analytics |
| `BULK_DNS_CONCURRENCY` | 64 | Parallel DNS lookups (one per unique domain) |
| `BULK_SMTP_CONCURRENCY` | 128 | Parallel SMTP sessions overall |
| `BULK_SMTP_SESSIONS_PER_DOMAIN` | 3 | |
| `BULK_SMTP_MAX_SESSIONS_PER_MX_PROVIDER` | 10 | Across all domains hosted at, e.g., Google |
| `BULK_SMTP_RCPTS_PER_TRANSACTION` | 25 | RCPTs per session before RSET |
| `BULK_SMTP_TIME_BUDGET_SECONDS` | 900 | Hard cap on the SMTP phase |
| `BULK_SMTP_CIRCUIT_BREAKER_FAILURES` | 12 | Consecutive connect failures that count as "port 25 blocked" |
| `BULK_GREYLIST_RETRY_DELAY_SECONDS` | 120 | One retry for 4xx responses if the budget allows |
| `BULK_MAX_CONCURRENT_JOBS` | 2 | Thread-pool size; extra jobs queue |
| `BULK_GENERATE_XLSX` | `true` | Build the Excel workbook at completion |
| `BATCH_MAX_EMAILS` | 200 | Limit for `POST /verify/batch` |
| `MAX_NETWORK_CONCURRENCY` | 40 | General network fan-out |

### Auth, privacy, credits

| Variable | Default | Notes |
|---|---|---|
| `JWT_SECRET` | dev value | **Must** be ≥32 random chars in production |
| `JWT_EXPIRE_MINUTES` | 1440 | Session + token lifetime |
| `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PASSWORD` / `SEED_ADMIN_NAME` | see `.env.example` | Default password is refused in production |
| `DATA_ENCRYPTION_KEY` | dev value | Fernet + blind-index key. **Changing it makes existing ciphertext unreadable** |
| `PRIVACY_ADMIN_CAN_VIEW_ALL` | `true` | Admins can download customers' uploaded lists (Admin → Uploads). `false` turns that off |
| `WELCOME_CREDITS` / `SEED_ADMIN_CREDITS` | 250 / 10 000 | Signup grant = the Free plan's first month |
| `PLAN_FREE_CREDITS` … `PLAN_SCALE_CREDITS` | 250 / 25 000 / 150 000 / 500 000 / 2 250 000 | Monthly allotments |
| `SALES_CONTACT_EMAIL` | empty | Inbox for Enterprise "Contact team" requests (falls back to `SEED_ADMIN_EMAIL`); also shown as an "Or email" link |
| `PLAN_PERIOD_DAYS` | 30 | |
| `CREDIT_COST_VERIFY`, `_BULK_ROW`, `_FINDER`, `_ACTIVITY`, `_SERVER_TEST`, `_DMARC`, `_BLACKLIST` | 1,1,2,1,1,1,1 | Per-call prices |
| `CREDIT_REFUND_UNKNOWN` | `true` | Refund `unknown` results |
| `ACTIVITY_PROVIDER` | `blended` | `heuristic` \| `demo_esp` \| `blended` |
| `ENGAGEMENT_WEBHOOK_SECRET` | dev value | Inbound ESP webhook auth |
| `WEBHOOK_SIGNING_SECRET` | `""` (falls back to `JWT_SECRET`) | HMAC for outbound job webhooks |
| `WEBHOOK_TIMEOUT_SECONDS` | 10 | |
| `USER_DATA_DAYS` | 2 | How long customers can open their lists, results and history |
| `ADMIN_DATA_DAYS` | 7 | How long admins can download the lists; then files and addresses are deleted |
| `DATA_RETENTION_DAYS` | 30 | Counts behind the charts and deleted customers' details. 0 = keep forever |

### Production guard

`validate_production_settings()` runs at startup when `APP_ENV=production`. The app **refuses to start** if `JWT_SECRET`, `DATA_ENCRYPTION_KEY` or `ENGAGEMENT_WEBHOOK_SECRET` are default or shorter than 32 chars, or if `SEED_ADMIN_PASSWORD` is the public default. Using SQLite only logs a warning.

---

## 5. Application startup and lifecycle

`app/main.py` → `lifespan()`:

1. Validate production settings (fatal problems raise `RuntimeError`).
2. `init_db()`: create `uploads/` and `results/`. If `AUTO_CREATE_SCHEMA`, run `create_all` plus `ensure_schema_upgrades()`, which adds missing columns and backfills `plan`/`username` on old SQLite DBs. Then seed the admin and give it a wallet.
3. Warm the disposable-domain and role-prefix caches (logged counts).
4. `bulk.resume_interrupted_jobs()`: re-queue any `pending`/`running` jobs left behind by a restart.
5. `retention.start_retention_worker()`: start a daemon thread that purges old data hourly.

On shutdown the retention worker is stopped.

> **Run exactly one Uvicorn worker.** Bulk jobs, the rate limiter, DNS/SMTP caches and job runtime info all live in process memory. `Procfile` and `scripts/start.sh` both pin `--workers 1`.

---

## 6. Request pipeline: middleware, errors, CORS

Middleware runs in this order (outermost first):

1. **`RequestContextMiddleware`** assigns or propagates `X-Request-ID` and adds `X-Response-Time-ms`. It also sets security headers: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`.
2. **`RateLimitMiddleware`** is a sliding-window limiter keyed by client IP, `RATE_LIMIT_PER_MINUTE` per 60 s. It skips `OPTIONS`, `/`, `/health`, `/docs`, `/openapi.json` and `/redoc`. When the limit is hit it returns `429` with a `Retry-After` header and `retry_after_seconds`.
3. **CORS**: allowed origins are `FRONTEND_ORIGIN`, `FRONTEND_ORIGINS`, and (outside production) `localhost:5173`/`127.0.0.1:5173`. It exposes `X-Request-ID`, `X-Response-Time-ms` and `Retry-After`.

**Error shape.** Every error is `{"detail": ...}`:

- `422` validation errors are flattened to `"field: message"` strings (or a list of them).
- `HTTPException` → `{"detail": exc.detail}`.
- An unhandled exception is logged with the request ID, and the response is `500 {"detail": "An unexpected server error occurred", "request_id": "..."}`.

Status codes used across the API: `400` bad input, `401` not authenticated / session invalid, `402` out of credits, `403` forbidden (role, service grant, disabled account), `404` not found or not owned, `429` rate limited.

---

## 7. Authentication and authorization

### Two credential types (`app/deps.py::get_current_user`)

| Type | How it is sent | Validation |
|---|---|---|
| **API key** | `X-API-Key: vm_live_…` or `Authorization: Bearer vm_live_…` | SHA-256 hash looked up in `api_keys` (not revoked). Owner must be active. `last_used_at` is updated at most every 5 minutes |
| **JWT session** | `Authorization: Bearer <jwt>` | HS256 signature + expiry, then a DB lookup of `auth_sessions` by `sid` + `jti`. The session must be unrevoked, unexpired and belong to `sub`. The user must be active |

The JWT payload holds `sub` (user id), `email`, `role`, `sid` (session id), `jti`, `iat` and `exp`. Each login creates a new `AuthSession` row, so sessions can be revoked one at a time (logout, admin revoke) or all at once (`/auth/logout-all`). That revocation is server-side, even though the token is a JWT.

API keys cannot manage API keys: `account.py::_require_session` returns 403 when the request came in with a key.

### Roles and grants

| Dependency | Rule |
|---|---|
| `get_current_user` | Any authenticated, active user |
| `require_admin` | `role == "admin"` |
| `require_end_user` | `role == "user"`. **Admins are "providers" and are blocked from product endpoints** (403) |
| `require_service("<id>")` | End user **and** `service_grants[id] == true` |

**Service catalog** (`services/service_access.py::SERVICE_CATALOG`), in groups:

| Group | IDs |
|---|---|
| clean | `verify`, `bulk`, `scoring`, `finder`, `activity` |
| reputation | `warmup`, `placement`, `server_test` |
| health | `blacklist`, `dmarc`, `deliverability` |

`users.service_grants` stores JSON (`{"verify": true, …}`). `NULL` means every service is enabled. `warmup`, `placement` and `deliverability` have no backend endpoint of their own. The grant only controls what the frontend shows.

### Account field rules (`services/account_validation.py`)

- Username: `^[a-zA-Z][a-zA-Z0-9._-]{2,29}$`, unique case-insensitively.
- Email: normalized to lowercase, unique.
- Password: 8–128 chars with at least one lowercase letter, one uppercase letter, one digit and one symbol (`PASSWORD_RE`). Hashed with bcrypt.

---

## 8. Data model

Defined in `app/models.py`. All timestamps are timezone-aware UTC.

```
users ─┬─< auth_sessions
       ├─< verifications >── bulk_jobs (SET NULL)
       ├─< bulk_jobs
       ├── credit_wallets (1:1)
       ├─< credit_ledger
       ├─< api_keys
       └─< address_rules
engagement_events     (standalone, keyed by email blind index)
deleted_users         (standalone archive)
```

All user-owned tables use `ON DELETE CASCADE` on `user_id`.

| Table | Purpose | Key columns / constraints |
|---|---|---|
| `users` | Accounts | `email` unique, `username` unique, `role ∈ {admin,user}`, `plan ∈ {free,starter,growth,business}`, `plan_period_start`, `service_grants` (JSON text), `is_active` |
| `auth_sessions` | One row per login | `id` (UUID = JWT `sid`), `jti` unique, `expires_at`, `revoked_at`, `ip_address`, `user_agent` |
| `verifications` | Every validation result | `original_email`, `normalized_email` and `details` are **Fernet ciphertext**. `email_blind_index` (HMAC) for exact search. `status ∈ {valid,invalid,risky,unknown}`, `risk`, `score` 0–100, the boolean check columns, `smtp_status`, `catch_all`, `bulk_job_id` |
| `bulk_jobs` | Bulk job state | `status ∈ {pending,running,completed,failed,cancelled}`, `total`/`processed`/per-status counts, `result_filename` (relative to `RESULTS_DIR`), `callback_url`, `error_message` |
| `credit_wallets` | Balance per user | PK `user_id`, `CHECK balance >= 0` |
| `credit_ledger` | Append-only credit history | `delta` (±), `balance_after`, `reason`, `service_key` (e.g. `verify`, `bulk`, `grant`, `plan_refill`, `refund_unknown`, `refund_cancelled`), `ref_id` |
| `api_keys` | Server-to-server keys | `prefix` (display only), `key_hash` SHA-256 unique, `last_used_at`, `revoked_at`. Max 10 active per user |
| `address_rules` | Per-user allow/block | `kind ∈ {allow,block}`, `value` = an email or a domain, unique `(user_id, value)`. Max 5 000 per user |
| `engagement_events` | ESP opens/clicks/etc. | `email_blind_index`, optional `email_ciphertext`, `event_type ∈ {open,click,reply,bounce,delivered,unsubscribe}`, `meta_json` |
| `deleted_users` | Archive of hard-deleted accounts | Identity snapshot, who deleted it and why, lifetime counts, credit totals, `metrics_json` (status distribution, activity by day…) so admin analytics survive deletion. Email, names and reason are blanked after `DATA_RETENTION_DAYS` |

---

## 9. API reference

Base path `/api/v1`. Full schemas are in Swagger at `/docs`. Legend: 🔓 public · 👤 any authenticated user · 🧑 end user (not admin) · 🎫 end user with that service grant · 🛡 admin · 🔑 webhook secret.

### Health

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/` | 🔓 | Service name, version, links |
| GET | `/health` | 🔓 | `status` (`healthy`/`degraded`), version, `smtp_check_enabled`, environment, `database`, `database_ok` |

### Auth: `/api/v1/auth`

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/register` | 🔓 | `{email, username, password, full_name}` → `TokenResponse` (201). Creates a `user` with welcome credits |
| POST | `/login` | 🔓 | `{email, password}` → `TokenResponse`. 401 for bad credentials, 403 if disabled |
| GET | `/me` | 👤 | `UserPublic` |
| POST | `/logout` | 👤 | Revoke the current session (204) |
| POST | `/logout-all` | 👤 | Revoke all of the user's sessions (204) |

`TokenResponse = {access_token, token_type: "bearer", user: UserPublic, session_id}`

### Verification

| Method | Path | Auth | Cost | Description |
|---|---|---|---|---|
| POST | `/verify` | 🎫 `verify` | 1 (refunded if `unknown`) | `{email}` → `VerifyResponse`. Applies the user's allow/block rules |
| POST | `/verify/batch` | 🎫 `verify` | 1 × N (unknowns refunded) | `{emails: [...]}`, at most `BATCH_MAX_EMAILS` after dedupe. Runs the bulk engine synchronously with a 25 s SMTP budget → `{total, counts, results[]}` |

**`VerifyResponse` (main fields):**

```jsonc
{
  "email": "jane.doe@acme.com",
  "normalized_email": "jane.doe@acme.com",
  "status": "valid",                 // valid | invalid | risky | unknown
  "sub_status": "mailbox_not_probed",
  "score": 90.0,                     // 0–100
  "risk": "low",                     // low | medium | high | unknown
  "confidence": "medium",            // high | medium | low
  "send_recommendation": "safe_to_send", // safe_to_send | caution | do_not_send
  "catch_all_score": null,           // 1–10, only when catch-all
  "free_email": false,
  "did_you_mean": null,              // e.g. "jane@gmail.com" for gmial.com
  "account": "jane.doe", "domain": "acme.com",
  "domain_age_days": 4200,
  "smtp_provider": "google", "mx_found": true, "mx_record": "aspmx.l.google.com",
  "firstname": "Jane", "lastname": "Doe",
  "checks": {
    "syntax": {"status": "pass", "reason": null},
    "domain": {"status": "pass", "reason": "..."},
    "mx": {"status": "pass", "hosts": [{"host": "...", "preference": 1}], "reason": "..."},
    "disposable": {"value": false},
    "role_based": {"value": false, "prefix": null},
    "smtp": {"status": "skipped", "reason": "...", "confident": false},
    "catch_all": {"value": null, "reason": "..."}
  },
  "score_reasons": ["Provider does not allow mailbox probing; ... (-10)"],
  "verification_gates": [{"id": "syntax", "label": "...", "required": true, "passed": true, "state": "pass", "detail": "..."}],
  "verified_at": "2026-12-04T10:00:00Z"
}
```

### Bulk

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/bulk` | 🎫 `bulk` | Multipart: `file` (`.csv`/`.txt`/`.xlsx`, ≤ `BULK_MAX_FILE_MB`), optional `callback_url`. Dedupes, **debits all unique rows up front**, stores the file and queues the job → `{job_id, status, total, unique_total, duplicates_removed, message}` |
| GET | `/bulk?limit=20` | 🧑 | The user's recent jobs |
| GET | `/bulk/{id}` | 🧑 | `BulkJobStatusResponse`: status, `phase` (`queued`/`syntax`/`dns`/`smtp`/`greylist_retry`/…), counts, `progress_percent`, `elapsed_seconds`, `rows_per_second`, `eta_seconds`, `download_ready`, `xlsx_ready` |
| POST | `/bulk/{id}/cancel` | 🧑 | Cancel a pending/running job. Credits for unprocessed rows are refunded |
| DELETE | `/bulk/{id}` | 🧑 | Delete a finished job, its rows and its files (204). Running jobs must be cancelled first |
| GET | `/bulk/{id}/download?format=csv\|xlsx\|zip&status=all\|valid\|invalid\|risky\|unknown` | 🧑 | CSV (optionally filtered by status, streamed), XLSX workbook (built lazily if missing) or ZIP |
| GET | `/bulk/{id}/preview?status=&limit=50&offset=0` | 🧑 | Paged rows from the result CSV: `{email, status, confidence, score, sub_status, reason, did_you_mean}` |

Jobs belong to their owner. Other users get `404`, and so does the owner after `USER_DATA_DAYS`. Admins use `GET /admin/uploads` and `GET /admin/uploads/{id}/download?file=original|results`, for `ADMIN_DATA_DAYS`.

### History and stats

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/history?page=&page_size=&search=&status=` | 🧑 | Paginated own verifications (decrypted). `search` is an **exact** email match via the blind index (emails are encrypted, so there is no substring search) |
| GET | `/stats` | 🧑 | `total_verified`, per-status counts and percents, `list_health_score`/`list_health_label`, `activity` (daily series), `recent` items |

### Services: `/api/v1/services`

| Method | Path | Grant | Cost | Body | Returns |
|---|---|---|---|---|---|
| POST | `/scoring` | `scoring` | 1 (refunded if unknown) | `{email}` | `VerifyResponse` |
| POST | `/finder` | `finder` | 2 | `{first_name, last_name, domain}` | Ranked candidates with `confirmed`, `best_guess`, `catch_all` |
| POST | `/activity` | `activity` | 1 | `{email}` | Activity score, band, telemetry, recommendation |
| POST | `/server-test` | `server_test` | 1 | `{domain, dkim_selector?}` | MX / SPF / DKIM / DMARC states, issues, score, grade, `complete` |
| POST | `/dmarc` | `dmarc` | 1 | `{domain}` | `state`, parsed + effective policy, inheritance, issues, recommendations |
| POST | `/blacklist` | `blacklist` | 1 | `{target}` (IPv4, IPv6 or domain) | Per-list results with meaning; `listed` / `clean` / `unknown`, `complete` |

### Credits: `/api/v1/credits`

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/me` | 👤 | Balance, plan, period, `prices`, `packs`, `plans`, `service_grants`, `service_catalog`. Runs a monthly refill first if one is due |
| GET | `/ledger?page=&page_size=` | 👤 | Paginated ledger + current balance |
| GET | `/fx-rates` | public | Live USD exchange rates (ExchangeRate-API, cached 6 h; 503 if never fetched). Prices are billed in USD; the UI shows other currencies as approximate (≈) |

### Account: `/api/v1/account` (🧑)

| Method | Path | Description |
|---|---|---|
| GET | `/api-keys` | List keys (prefix only) |
| POST | `/api-keys` | `{name}` → key returned **once** (201). Session auth only |
| DELETE | `/api-keys/{id}` | Revoke (204) |
| GET | `/rules` | List allow/block rules |
| POST | `/rules` | `{value, kind: allow\|block}`. `value` is an email or a domain (201) |
| DELETE | `/rules/{id}` | Remove (204) |

### Admin: `/api/v1/admin` (🛡)

| Method | Path | Description |
|---|---|---|
| GET | `/overview` | User and session counts, totals, DB, version, privacy flag |
| GET | `/sessions?active_only=` | Sessions with user email/role, IP, UA |
| POST | `/sessions/{id}/revoke` | Revoke a session |
| GET / POST | `/users` | List (paginated) / create user (any role) |
| PATCH | `/users/{id}` | Update username, name, role, active, password |
| DELETE `/users/{id}` or POST `/users/{id}/delete` | | Archive to `deleted_users`, then hard-delete (cascade + files). Cannot delete yourself or the last active admin |
| GET | `/deleted-users` | Archive list |
| GET / PUT | `/users/{id}/services` | Read / replace service grants |
| POST | `/credits/grant` | `{user_id, amount, note}` |
| POST | `/credits/grant-pack` | `{user_id, pack_id}` |
| POST | `/credits/assign-plan` | `{user_id, plan_id, grant_credits}` |
| GET | `/enterprise-inquiries` | Enterprise "Contact team" requests, newest first |
| GET | `/analytics` | Platform KPIs: users (including deleted), verifications, credits, rates, plan/status distributions, 14-day series, top services, generated insights |
| GET | `/queries/user?q=` | Find a user by id, email, username or partial match → profile, balance, grants, counts, recent ledger |

### Webhooks

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/webhooks/engagement` | 🔑 `Authorization: Bearer <ENGAGEMENT_WEBHOOK_SECRET>` or `X-Webhook-Secret` | `{events: [{email, event_type, occurred_at?, source?, meta?}]}`, at most 200 per call → `{ok, saved, errors}` |

---

## 10. The validation pipeline

Entry point: `services/validator.py::validate_email_address(raw_email, …)` → `ValidationResult`. The bulk engine calls the same function with pre-computed `dns_result`, `prechecked_smtp`, `prechecked_catch_all` and `prechecked_syntax`, so single and bulk results use identical logic.

```
raw email
  │
  ▼
1. Syntax (email-validator, length ≤ 254) ── fail ──► invalid, score 0, everything else skipped
  │
  ▼
2. DNS: domain exists? MX hosts? (falls back to A/AAAA)          [cache: 60 s TTL, 8192 entries,
  │       • null MX (RFC 7505) → no mail                            transient results not cached]
  │       • at least one MX host must resolve to a PUBLIC IP (catches parked domains
  │         with MX → localhost / private IPs / nonexistent hosts); lookup errors are not penalised
  │       • transient errors (timeout/SERVFAIL) → "dns_ambiguous" 
  ▼
3. Local signals: disposable domain (list OR MX host belongs to a disposable service)?
  │                role prefix? "toxic" local part (abuse@, spamtrap…)?
  │
  ▼
4. SMTP (only if MX exists, SMTP enabled, and not disposable/role):
  │     • probe-blocking majors (Gmail/Outlook.com/…) → not probed unless opted in
  │     • accept-all platforms (Yahoo/AOL/Yahoo-hosted ISPs, detected by domain or MX) → never probed
  │     • otherwise EHLO → MAIL FROM → RCPT TO <target>
  │     • reply classified by RFC 3463 enhanced code first, then provider phrases, then keywords:
  │       2xx accepted · 5.1.1/5.1.10 + M365 "5.4.1 … Access denied" = mailbox does not exist
  │       · 5.2.1 disabled · 5.2.2 full (all confident rejects, sub_status says which)
  │       · 5.7.x / IP-reputation text = policy (untestable, never "invalid") · 4xx = temporary
  │     • dead-host cache (10 min) so an unreachable MX costs one timeout
  ▼
5. Catch-all: RCPT TO a random unlikely local part on the same domain      [cache 5 min]
  │
  ▼
6. Enrichment: free-mail flag, did-you-mean (typo map + edit distance), first/last name
  │            from local part, SMTP provider from MX, domain age via RDAP, sub_status
  ▼
7. Scoring → score, status, risk, confidence, send_recommendation, reasons
  │
  ▼
8. Verification gates (7 human-readable pass/fail/unknown checks for the UI)
  │
  ▼
9. Per-user allow/block rules override the final status (address_rules.apply_rules)
```

**SMTP is evidence, not proof.** Provider anti-abuse rejects are never counted as "mailbox does not exist". Only replies whose status code or text says the mailbox is unknown, disabled or full count as a confident rejection. Reply samples from Google Workspace, Microsoft 365, Postfix, Exim and cPanel are pinned in `tests/test_smtp_reply_classification.py`.

**Domain age** (single checks only, not bulk) is looked up via RDAP for the registrable domain, cached for 7 days (failures for 1 hour), skipped for free-mail providers, and bounded to one ~4 s request.

**Reference data** in `app/data/` is loaded once (`lru_cache`). Refresh the disposable list with `python scripts/update_disposable_domains.py`, then restart.

---

## 11. Scoring and classification

`services/scoring.py::compute_score` is deterministic and explainable. Every penalty adds a reason string such as `"Disposable/temporary email domain (-35)"`.

**Penalties (from a base of 100):**

| Signal | Δ |
|---|---|
| Invalid syntax | → 0, invalid |
| Domain does not exist (not ambiguous) | → 0, invalid |
| DNS inconclusive | −25 |
| No MX (ambiguous / definite) | −20 / −50 |
| Disposable | −35 |
| Role-based | −10 |
| Likely typo of a common provider | −30 |
| SMTP confident reject | −45 |
| SMTP ambiguous reject / non-confident accept / inconclusive | −25 |
| Mailbox not probeable (blocked, timeout, skipped, provider policy) | −10 |
| Catch-all | −20 |
| Accepted but catch-all unknown | −10 |

**Status decision (in order):**

| Condition | Status | Confidence |
|---|---|---|
| Confident SMTP reject, or definite missing MX | `invalid` | high |
| DNS inconclusive and domain not confirmed | `unknown` | low |
| Disposable, role, catch-all, or typo | `risky` | medium |
| SMTP accepted + confident + not catch-all, score ≥ 80 | `valid` | **high** |
| Domain + MX OK, not catch-all, mailbox untestable, score ≥ 80 (non-strict mode) | `valid` | **medium** (`sub_status = mailbox_not_probed`) |
| One of the two above but score < 80 | `risky` | medium |
| Anything else (e.g. greylisted, ambiguous) | `unknown` | low |

`send_recommendation`: `valid` → `safe_to_send`, `invalid` → `do_not_send`, otherwise `caution`.

With `VALID_REQUIRES_SMTP_CONFIRMATION=true` (strict mode), the medium-confidence `valid` path is turned off.

`catch_all_score` (1–10) is a heuristic for catch-all domains. Name-like local parts on business mail hosts score high. Random strings, long digit runs, role and disposable addresses score low.

---

## 12. Bulk engine and job lifecycle

### Upload → job

1. `bulk_input.parse_email_list` reads CSV/TXT/XLSX. It detects the delimiter (`,` `;` tab), picks the email column by header name (`email`, `e-mail`, `mail`…) or by content, strips `Name <a@b>` wrappers, and handles non-UTF-8 encodings. `dedupe()` removes duplicates case-insensitively.
2. Credits for **all unique rows** are debited before queueing (402 if the balance is short).
3. The file is saved to `STORAGE_DIR/uploads/user_<id>/<job_id>_<safe_name>`, a `BulkJob` row is created as `pending`, and `submit_job()` hands it to a `ThreadPoolExecutor(BULK_MAX_CONCURRENT_JOBS)`.

### `BulkEngine` phases (`services/bulk_engine.py`)

1. **syntax**: check every row. Invalid rows are finalized right away and yielded in batches of 1000.
2. **dns**: resolve each **unique domain** once, in parallel (`BULK_DNS_CONCURRENCY`). Rows that need no SMTP are finalized here: bad domain, no MX, disposable, role, major providers, SMTP disabled.
3. **smtp**: the remaining domains are probed with **one SMTP session per domain chunk** (EHLO + MAIL FROM once, then up to 25 RCPT TO, with a catch-all probe per domain). Concurrency limits apply at three levels: global, per domain and per MX provider. Safety valves:
   - **Time budget** (`BULK_SMTP_TIME_BUDGET_SECONDS`): rows not probed in time are classified from DNS/MX evidence.
   - **Circuit breaker**: after N consecutive connection failures with zero successes, port 25 is assumed blocked and probing stops.
   - **Dead-host cache**: shared across jobs.
4. **greylist_retry**: addresses that got a 4xx are retried once after `BULK_GREYLIST_RETRY_DELAY_SECONDS`, if there is budget left.

Results are yielded as `(row_index, ValidationResult)` batches. The worker persists them (encrypted) in groups of 500 and commits progress roughly every 1.5 s. Between batches it checks the DB for a `cancelled` status. Live phase, rate and ETA are kept in the process-local `_runtime` dict.

### Completion

- Writes `results/user_<id>/<job_id>.csv` (columns in `bulk_results.CSV_FIELDS`) and, if enabled, an `.xlsx` with Summary, Valid, Risky, Invalid and Unknown sheets.
- Sets the status to `completed` (or `cancelled`) and fires the outbound webhook if a `callback_url` was given.
- **Credit settlement:** refunds every `unknown` row. On cancel, also refunds the unprocessed rows. On a crash, the job becomes `failed` and the unprocessed rows are refunded.

### State machine

```
pending ──► running ──► completed
   │           │  └───► failed      (exception; unprocessed rows refunded)
   └───────────┴──────► cancelled   (user; pending = full refund, running = unprocessed refunded)
```

### Restart behavior

At startup `resume_interrupted_jobs()` takes every `pending`/`running` job, deletes its partial verifications, resets its counters and re-queues it from the stored upload. If the upload file is gone, the job becomes `failed`.

**Throughput target:** 50k rows in under 20 minutes (benchmark: `tests/load/benchmark_50k.py`).

---

## 13. Credits and billing

Implemented in `services/credits.py`. There is no payment integration yet: admins grant credits by hand.

- **Wallet:** one row per user, `balance >= 0` enforced by a DB constraint.
- **`debit()`:** locks the wallet row (`SELECT … FOR UPDATE` on Postgres), returns `402` if the balance is too low, otherwise subtracts and writes a ledger row in the same transaction. A monthly refill check runs first.
- **`credit()`:** adds credits and writes a ledger row. Used for grants, refills and refunds.
- **Fair billing:** `unknown` results are refunded (`CREDIT_REFUND_UNKNOWN`).
- **`charged()` context manager:** every paid endpoint debits inside `with charged(...)`. If the request then fails (bad input → 400, or any server/network error), the debit is refunded in full (`service_key="refund_failed"`). Customers are never billed for a failed request.
- **New users** get `WELCOME_CREDITS` on the `free` plan. The seed admin gets `SEED_ADMIN_CREDITS`.

| Plan | Credits / month | Price (USD / month) | Refill |
|---|---|---|---|
| free | 250 | 0 | Reset to 250 on the 1st of each month (no rollover) |
| starter | 25 000 | 23.99 | Every `PLAN_PERIOD_DAYS` |
| growth | 150 000 | 84.99 | ✓ |
| business | 500 000 | 249 | ✓ |
| scale | 2 250 000 | 899 | ✓ |

These are the default prices: an admin can change paid plan and pack prices under Admin → Plans & pricing
(`price_overrides` table, `GET`/`PUT /api/v1/admin/pricing`; see [`docs/credits.md`](../docs/credits.md)).
Annual billing = 10 × monthly, paid once upfront; credits still arrive month by month.
Unused plan credits roll over while the plan is active and stay 90 days after a cancellation
(`PLAN_CANCEL_GRACE_DAYS`); pack credits never expire.
Packs and full details: [`docs/credits.md`](../docs/credits.md).

Refills are **lazy**. `maybe_refill_plan()` runs on `/credits/me`, `/credits/ledger` and every `debit()`. There is no scheduler.

---

## 14. Deliverability services

Every DNS check separates **missing** (NXDOMAIN / no record) from **unknown** (timeout, SERVFAIL). A failed lookup is never reported as a missing record, and a response with `complete: false` tells the UI the grade is provisional. All lookups use EDNS0 (1232 bytes), so large TXT answers are not truncated.

| Function | Module | What it does |
|---|---|---|
| `check_email_auth(domain, dkim_selector=None)` | `dns_auth` | Runs MX, SPF, DKIM and DMARC in parallel. Score: 25 each (SPF `warning` and DMARC `monitoring` = 15). Grade A–F |
| ↳ MX | | Null MX, MX hosts that don't resolve (`broken`) |
| ↳ SPF (RFC 7208) | | Exactly one record, recursive DNS-lookup count (> 10 = permerror), `all` qualifier (`+all`/`?all` = weak), `ptr`, include loops, includes without SPF |
| ↳ DKIM (RFC 6376) | | ~23 common selectors in parallel, or the customer's own selector (definitive). Revoked keys, **real key size** from the public key (< 2048 flagged) |
| ↳ DMARC (RFC 7489) | | `v=DMARC1` first, single record, valid `p`, `pct`, `rua`. Subdomains inherit the organizational domain's `sp`/`p` |
| `check_dmarc(domain)` | `dns_auth` | DMARC state (`missing` / `invalid` / `monitoring` / `enforced` / `unknown`) + recommendations |
| `check_blacklists(target)` | `dnsbl` | IPv4/IPv6 or domain (up to 4 A/AAAA records). IP lists: Spamhaus ZEN, SpamCop, Barracuda, PSBL, Mailspike. Domain lists: Spamhaus DBL, SURBL. **Each list's return codes are interpreted**: Spamhaus `127.255.255.x` refusals and NXDOMAIN-hijack answers are `unknown`, never `listed`. Listings include their meaning (SBL / XBL / PBL / phishing…). Private/reserved IPs are rejected |
| `find_email_candidates(first, last, domain)` | `deliverability` | 10 common patterns (accent-safe names). Validated together in one SMTP session per domain with a single catch-all probe. Ranked: confirmed → status → confidence → pattern frequency. Returns `best_guess`, `confirmed_count`, `catch_all` |
| `resolve_activity(db, email)` | `activity` | Combines stored ESP engagement events (by blind index) and/or demo telemetry with a mailbox-quality heuristic, depending on `ACTIVITY_PROVIDER` |

**Blocklist licensing:** Spamhaus public mirrors are free only for non-commercial, low-volume use, and refuse queries from public resolvers. Set `SPAMHAUS_DQS_KEY` for commercial use. Barracuda requires registering the querying DNS server.

---

## 15. Privacy, security, retention

- **Encryption at rest:** `original_email`, `normalized_email` and `details` in `verifications` are stored as `enc:v1:<Fernet token>`. The key is SHA-256(`DATA_ENCRYPTION_KEY`). Uploaded lists and result files use the same key and prefix (`privacy.write_encrypted_file`), so they only open through the API. Rows and files without the prefix are treated as legacy plaintext.
- **Blind index:** HMAC-SHA256 of the lowercased email allows exact lookups (history search, engagement events) without storing plaintext.
- **Tenant isolation:** `tenancy.apply_owner_scope` filters every history/stats/bulk query by `user_id`. Admins can download customers' uploaded lists, unless `PRIVACY_ADMIN_CAN_VIEW_ALL=false`; each download is logged.
- **Passwords:** bcrypt. **API keys:** only the SHA-256 is stored, and the plaintext is shown once.
- **File safety:** upload names are sanitized. Download paths are resolved and checked to stay inside `RESULTS_DIR` (no path traversal).
- **SSRF guard for callbacks:** only `https` is allowed (`http` too outside production), with no credentials in the URL. The host must resolve to public IPs only, and this is checked again at send time. Redirects are not followed.
- **Retention:** a daemon thread runs `purge_expired()` hourly. After `ADMIN_DATA_DAYS` it deletes uploaded lists and result files and blanks the addresses in `verifications`; the counts left for the charts go after `DATA_RETENTION_DAYS`, together with who deleted customers were. Customers stop seeing their data after `USER_DATA_DAYS` (checked on every request).
- **User deletion:** `user_deletion.archive_and_delete_user` writes a `deleted_users` snapshot with aggregated metrics, removes the user's files and hard-deletes the user (DB cascades).

---

## 16. Webhooks (inbound and outbound)

**Outbound (bulk job finished):** a `POST` to `callback_url` with JSON `{event: "bulk.completed"|"bulk.cancelled"|"bulk.failed", job_id, status, counts…}`.

Headers:
```
X-ValiMail-Event: bulk.completed
X-ValiMail-Signature: sha256=<hex HMAC-SHA256(body, WEBHOOK_SIGNING_SECRET or JWT_SECRET)>
```
Delivery runs in a background thread with 4 attempts (immediately, then +1 s, +5 s, +25 s).

**Inbound (ESP engagement):** point SendGrid, Mailgun or SES event webhooks (or a Zapier bridge) at `POST /api/v1/webhooks/engagement` with the shared secret. Events are stored by blind index and feed the Activity service.

---

## 17. Database and migrations

- **Dev:** SQLite with WAL, `synchronous=NORMAL` and `busy_timeout=30s`, so the bulk worker can write while the API reads. The schema comes from `create_all` plus `ensure_schema_upgrades()`.
- **Prod:** PostgreSQL 16 with `AUTO_CREATE_SCHEMA=false`. The schema is managed by Alembic:

```bash
python -m alembic upgrade head                     # apply
python -m alembic revision --autogenerate -m "…"   # new migration after editing models.py
```

Migrations: `0001_initial_schema` → `0002_user_plans` → `0003_complete_schema`. The container entrypoint (`scripts/start.sh`) runs `alembic upgrade head` automatically unless `AUTO_CREATE_SCHEMA=true`.

When you add a column, update **both** `models.py` + a new Alembic revision **and** (for SQLite dev DBs) `database.ensure_schema_upgrades()`.

---

## 18. Testing

```bash
cd backend
python -m pytest -q
```

`tests/conftest.py` raises the rate limit so the suite isn't throttled. No test needs live SMTP: `tests/fake_smtp.py` provides an in-process SMTP server, and DNS/SMTP calls are mocked.

| Area | Test files |
|---|---|
| Syntax, role, disposable, scoring | `test_syntax.py`, `test_role_disposable.py`, `test_scoring.py` |
| Validator + provider policy | `test_validator_mocked.py`, `test_provider_smtp_policy.py`, `test_enrichment.py` |
| Bulk | `test_bulk_input.py`, `test_bulk_csv.py`, `test_bulk_engine.py`, `test_bulk_network_cache.py`, `test_bulk_api.py` |
| Auth, RBAC, grants | `test_auth_rbac.py`, `test_service_grants.py` |
| Credits | `test_credits.py` |
| Admin, user lifecycle | `test_admin_user_lifecycle.py`, `test_user_deletion.py` |
| Deliverability, activity | `test_deliverability.py`, `test_activity.py` |
| Production hardening | `test_production_hardening.py` |

Load test: `python -m tests.load.benchmark_50k`.

---

## 19. Deployment

| Target | Files | Notes |
|---|---|---|
| **Docker** | `Dockerfile` | `python:3.12-slim`, non-root user `app` (uid 10001), `/data` volume, healthcheck on `/health`. Entrypoint `scripts/start.sh` runs migrations, then Uvicorn with 1 worker and proxy headers |
| **Fly.io** | `fly.toml` | Region `bom`, 1 GB VM, volume `vali_mail_data` → `/data`. **`auto_stop_machines = "off"`, `min_machines_running = 1`** so a machine never stops mid-job. Set secrets with `fly secrets set DATABASE_URL=… JWT_SECRET=… DATA_ENCRYPTION_KEY=… ENGAGEMENT_WEBHOOK_SECRET=… SEED_ADMIN_PASSWORD=…` |
| **Hostinger VPS** | `../deploy/hostinger/` | `docker-compose.yml` with `db` (Postgres), `api` and `web` (Caddy + SPA, automatic HTTPS). `setup.sh` bootstraps it and `backup.sh` dumps the DB. The API runs with `TRUST_PROXY_HEADERS=true` |
| **Heroku-style** | `Procfile`, `runtime.txt` | `uvicorn … --workers 1` |

**Production checklist:**

- `APP_ENV=production`, PostgreSQL `DATABASE_URL`, `AUTO_CREATE_SCHEMA=false`.
- Random 32+ char `JWT_SECRET`, `DATA_ENCRYPTION_KEY`, `ENGAGEMENT_WEBHOOK_SECRET` and `WEBHOOK_SIGNING_SECRET`. Back up `DATA_ENCRYPTION_KEY`: losing it makes stored emails unreadable.
- A strong `SEED_ADMIN_PASSWORD`.
- `STORAGE_DIR` on a persistent volume.
- `FRONTEND_ORIGIN` set to the real site URL. `TRUST_PROXY_HEADERS=true` behind a reverse proxy.
- `SMTP_HELO_HOST` / `SMTP_MAIL_FROM` on a domain you own, with forward and reverse DNS. The host must allow outbound port 25 (many clouds block it; the engine then falls back to DNS/MX-only results).
- Exactly one API process.

---

## 20. Known issues and caveats

**Fixed in the Dec 2026 hardening pass:** `.env.example` credit-pack names; charging for bad input / failed requests (now `charged()`); spoofable session IP (now honours `TRUST_PROXY_HEADERS`); constant-time webhook secret check; `/services/scoring` now applies allow/block rules and returns the same payload as `/verify`; refund when a job cannot resume after restart; DNSBL false "listed" results; dead SORBS list; DNS timeouts reported as "missing"; Microsoft 365 unknown-user replies classified as policy; Yahoo-platform accept-all false positives; MX → localhost / nonexistent MX hosts passing as deliverable; uncached domain-age lookups.

Still open:

1. **The root `README.md` is partly out of date** (describes SQLite-only history, no auth). This file and the frontend README are the source of truth.
2. **Single-process design.** The rate limiter, caches, job runtime and job queue are all in memory. Scaling out needs Redis plus a real worker queue first.
3. **Mailbox checks depend on infrastructure, not just code.** Outbound port 25, a clean IP, and a PTR record matching `SMTP_HELO_HOST` are required for SMTP results. Without them, results fall back to DNS/MX evidence ("valid / medium confidence" = domain and MX verified, mailbox not probed).
4. **Organizational domain is approximated** (last two labels, or three for `co.uk`-style suffixes) for DMARC inheritance and domain age, not the full Public Suffix List.
5. **`dns_auth.normalize_domain` uses IDNA 2003** (Python's built-in codec); a few newer IDNs may be rejected.
