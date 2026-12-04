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
- REST API with Swagger/OpenAPI at `/docs`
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

### URLs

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

## Production evolution (presentation only — not implemented)

- PostgreSQL instead of SQLite
- Redis + Celery/RQ workers
- Object storage for uploads/results
- Auth / API keys / quotas / billing
- Rate limiting, multiple workers, containers, cloud hosting
- Monitoring/tracing, result caching, IP reputation strategy
- Data retention/deletion policy and security review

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
