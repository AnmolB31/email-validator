# Vali-Mail — Email Validation

> **Bulk validation overhaul (Dec 2026):** 50k rows in minutes, valid emails with confidence levels, Excel/filtered downloads. See [CHANGES.md](CHANGES.md).

Production-style, locally hosted email validation product (NeverBounce/Kickbox-inspired) that runs at **INR 0** infrastructure cost on a Windows laptop.

> **POC disclaimer:** This demonstrates multi-signal validation UX and architecture. It is **not** a claim of production-grade mailbox-existence accuracy.

## Features

- Single email verification with explainable confidence score
- Bulk CSV upload (up to 50,000 rows / 25 MB) with progress + downloadable results
- Checks: syntax · DNS/MX · disposable domain · role address · best-effort SMTP · catch-all heuristic
- Classification: Valid / Invalid / Risky / Unknown
- Dashboard stats + verification history (SQLite)
- **Services suite** (mega-menu style): validation, scoring, finder, activity, warmup planner, inbox placement simulator, server auth test, blacklist monitor, DMARC monitor, deliverability dashboard
- REST API with Swagger/OpenAPI at `/docs`; API keys (`X-API-Key`) for server-to-server use
- Accounts: email + password with **email verification**, **Sign in with Google**, **forgot / reset password** by email, per-login revocable sessions
- Credits wallet with plans, packs and fair billing (unknown results refunded)
- Demo-safe when outbound SMTP (port 25) is blocked — returns Unknown, never crashes

## Stack

| Layer    | Technology                                      |
|----------|-------------------------------------------------|
| Frontend | React, Vite, TypeScript, Tailwind, Recharts     |
| Backend  | Python 3.11+, FastAPI, SQLAlchemy, **PostgreSQL** |
| Checks   | email-validator, dnspython, smtplib (best-effort) |

No paid APIs or Docker required for the local POC.

## Repository layout

```
email-validator-poc/
├── backend/          # FastAPI + SQLAlchemy + Alembic (PostgreSQL)
├── frontend/         # React SaaS UI
├── docs/             # Production documentation pack
├── docker-compose.yml
├── samples/          # Demo CSV files for bulk verification
└── README.md
```

## Windows PowerShell setup

### 0. PostgreSQL

```powershell
cd "email-validator-poc"
docker compose up -d
```

Or use a Neon connection string in `backend/.env`. See `docs/database.md`.

### 1. Backend

```powershell
cd "email-validator-poc\backend"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m alembic upgrade head
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

> On some Windows setups, running `uvicorn` directly can fail with "Access is denied". Prefer `python -m uvicorn` as shown above.


### 2. Frontend (new terminal)

```powershell
cd "email-validator-poc\frontend"
npm install
Copy-Item .env.example .env   # optional; defaults to http://localhost:8000
npm run dev
```

### Sign in with Google, email verification and password reset

All three work out of the box in development (emails are printed in the API log instead of sent); production needs these settings in `backend/.env`:

| Feature | Setting | Where to get it |
|---|---|---|
| Google sign-in | `GOOGLE_CLIENT_ID` | Google Cloud Console → APIs & Services → Credentials → OAuth client ID (Web). Add your site (and `http://localhost:5173`) under *Authorized JavaScript origins*. Without it the Google button is hidden. |
| CAPTCHA on sign-up and "forgot password" | `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY` | Free at dash.cloudflare.com → Turnstile → Add widget (hostname = your domain). Set both or neither; without them there is no CAPTCHA. Cloudflare's test keys for local use are in `backend/.env.example`. |
| Verification + password reset emails | `MAIL_SMTP_HOST`, `MAIL_SMTP_PORT`, `MAIL_SMTP_USERNAME`, `MAIL_SMTP_PASSWORD`, `MAIL_FROM` | Any SMTP relay (Brevo, SendGrid, Mailgun, SES, Postmark, or Google Workspace with an app password). Without it, in development the reset link is printed in the API log. |

New email/password sign-ups must click the emailed link before they can use any service (`REQUIRE_EMAIL_VERIFICATION=true`, the default). Google sign-ups, admin-created accounts and accounts that existed before the upgrade are already verified; an admin can also verify a customer from the Users page.

### Where sign-ins come from

Admin → Monitoring → Active sessions and each user's Security activity show the city, region and country next to every IP address. The lookup runs on your own server in the free [DB-IP](https://db-ip.com) "IP to City Lite" database (CC BY 4.0, credited under each table), so no IP address is sent to a third party. The ~130 MB file is downloaded to `STORAGE_DIR/geoip` on first start and refreshed monthly; until then, or with `GEOIP_ENABLED=false`, only the IP is shown. Private addresses (including `::1` when you run it locally) show as "Local network".

### Public website and SEO

Visitors who are not signed in see the public website at `/` (features, live pricing from `GET /api/v1/credits/catalog`, API overview, FAQ); signed-in users still get their dashboard there. For the page's canonical link, social-preview tags (`public/og-image.png`), `robots.txt` and `sitemap.xml`, build the frontend with `VITE_SITE_URL=https://your-domain` (the Hostinger `docker-compose.yml` passes `https://${DOMAIN}` automatically; on Netlify set it under Site settings → Environment variables).

Run `python -m alembic upgrade head` after pulling (adds `users.google_sub`, `users.email_verified_at`, `password_reset_tokens` and `email_verification_tokens`).

### Account settings

Every user (and admin) has **Account settings** in the account menu (`/account`, `/admin/account`):

- **Profile**: change full name and username (unique, case-insensitive).
- **Email**: a verified account needs its current password; a link goes to the *new* address and the
  account keeps the old one until it is opened. The old address is told about the request, and
  confirming signs out other devices. Accounts still verifying their sign-up address can fix a typo
  directly (a new sign-up link is sent).
- **Password**: needs the current password; signs out every other device. Google-only accounts can
  set a first password here.
- **Security activity**: per-user history (`account_events`: sign-up, verification, email / password /
  username changes, Google linking) with time and IP. Values such as passwords are never stored.

Schema notes: emails and usernames are stored lower-case so lookups use their unique indexes;
history-style tables use `(user_id, created_at)` composite indexes; SQLite enforces foreign keys
(`PRAGMA foreign_keys=ON`). Migration `20261205_0006` applies all of this on PostgreSQL.

### Secrets and git

Real settings live only in `.env` files, which git ignores (`backend/.env`, `frontend/.env`,
`deploy/hostinger/.env`). Commit only the `*.env.example` templates, with placeholder values.
Databases, dumps, backups, uploads, results, keys and credential JSON files are ignored too.

After cloning, turn on the pre-commit check that blocks secrets even if someone force-adds them:

```bash
git config core.hooksPath .githooks
```

In production the API refuses to start while `JWT_SECRET`, `DATA_ENCRYPTION_KEY` or
`SEED_ADMIN_PASSWORD` still have their default values.

## URLs

| Surface | URL |
|---------|-----|
| UI | http://localhost:5173 |
| API | http://localhost:8000 |
| Swagger | http://localhost:8000/docs |
| Health | http://localhost:8000/health |

## SMTP-disabled demo mode (recommended on corporate Wi‑Fi)

Edit `backend/.env`:

```env
SMTP_CHECK_ENABLED=false
```

Restart the backend. Syntax, DNS/MX, disposable, role, and scoring still work; SMTP/catch-all are reported as skipped/unknown with clear reasons. **Never fabricates a positive SMTP result.**

## Sample bulk CSVs

- `samples/demo_emails.csv` — short mixed demo set
- `samples/demo_emails_100.csv` — ~100 rows for progress demo

## Backend tests

```powershell
cd "email-validator-poc\backend"
.\.venv\Scripts\Activate.ps1
python -m pytest -q
```

Tests cover syntax, role/disposable detection, scoring boundaries, CSV parsing, and mocked validator paths — **no live SMTP dependency**.

## API overview

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/health` | Health + SMTP flag |
| POST | `/api/v1/verify` | Single verification |
| POST | `/api/v1/bulk` | Upload CSV job |
| GET | `/api/v1/bulk/{id}` | Job progress |
| GET | `/api/v1/bulk/{id}/download` | Result CSV |
| GET | `/api/v1/history` | Paginated history |
| GET | `/api/v1/stats` | Dashboard metrics |

### Example

```powershell
curl -X POST http://localhost:8000/api/v1/verify `
  -H "Content-Type: application/json" `
  -d "{\"email\": \"not-an-email\"}"
```

## Suggested presentation flow

1. Open Dashboard — empty or seeded stats
2. Explain multi-signal validation (not regex-only)
3. Verify `not-an-email` → Invalid, score 0
4. Verify a real-format address → walk through each check card + score reasons
5. Upload `samples/demo_emails.csv` → watch progress → download CSV
6. Open History
7. Open API Docs / Swagger
8. Mention production evolution path (below) — not implemented in this POC

## Already production-ready

- PostgreSQL + Alembic migrations (SQLite only for tests / quick local runs)
- Auth: JWT sessions, API keys, Google sign-in, password reset, admin console, per-user service grants
- Rate limiting, encryption of emails at rest, 30-day data retention
- Docker deploy with HTTPS (`deploy/hostinger/`)

## Still to do for scale

- Redis-backed rate limits and a separate worker process for bulk jobs (needed for more than one API instance)
- Object storage for uploads/results
- Payments (credits are granted by an admin today)
- Monitoring/tracing

## Cost model (this POC)

| Item | Cost |
|------|------|
| React/Vite, FastAPI, SQLite, DNS libs | INR 0 |
| Local laptop hosting | INR 0 |
| Domain / paid validation API | Not required |

**Expected cash cost to demo: INR 0.**

## License / notes

Local POC for internal presentation. Do not present SMTP results as guaranteed mailbox proof.
# email-validator
