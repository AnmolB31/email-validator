# Database — Vali-Mail (PostgreSQL-first)

## Why leave SQLite?

SQLite is excellent for demos and unit tests, but it is a **single-writer file database**. Under web load you hit:

| Limitation | Effect on Vali-Mail |
|------------|---------------------|
| One writer at a time | Bulk jobs + concurrent verifies → `database is locked` |
| No real connection pool across processes | Multiple Uvicorn workers fight over one file |
| Weak horizontal scale | Cannot run 2+ API instances safely |
| Ephemeral disks on free PaaS | Data disappears on redeploy |
| Limited ops tooling | Harder backups, replicas, observability |

**PostgreSQL** is the industry default for SaaS APIs: concurrent connections, JSONB, constraints, indexes, managed backups, and replicas.

---

## Target architecture

```text
FastAPI workers  ──pool──►  PostgreSQL 16
                               ├── bulk_jobs
                               └── verifications (FK → bulk_jobs)
Alembic migrations control schema (not create_all in prod)
```

| Environment | Engine | How schema is applied |
|-------------|--------|------------------------|
| Unit tests | SQLite file | `AUTO_CREATE_SCHEMA=true` |
| Local / staging / prod | **PostgreSQL** | `alembic upgrade head` |

---

## Step-by-step setup

### Step 1 — Install Docker Desktop (recommended local path)

1. Install [Docker Desktop for Windows](https://www.docker.com/products/docker-desktop/)
2. Start Docker and wait until it is running
3. From the repo root:

```powershell
cd "c:\Users\AnmolBhoyar\OneDrive - NewRocket\Desktop\Personal\POC for presentation\email-validator-poc"
docker compose up -d
docker compose ps
```

You should see `vali-mail-postgres` healthy on port **5432**.

**What this does:** runs official `postgres:16-alpine`, creates DB/user `vali_mail`, persists data in Docker volume `vali_mail_pgdata`, enables `pgcrypto` / `uuid-ossp`.

---

### Step 1b — Alternative: free hosted Postgres (no Docker)

If you cannot install Docker yet, use **Neon** (free):

1. https://neon.tech → create project → copy connection string  
2. Convert to SQLAlchemy form:

```env
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST/neondb?sslmode=require
```

Same Alembic steps below work unchanged.

Other managed options: Supabase, Railway Postgres, Render Postgres, AWS RDS.

---

### Step 2 — Backend Python deps

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

New packages:

- `psycopg[binary]` — PostgreSQL driver (SQLAlchemy dialect `postgresql+psycopg://`)
- `alembic` — versioned schema migrations

---

### Step 3 — Configure `.env`

```powershell
Copy-Item .env.example .env
```

Ensure:

```env
DATABASE_URL=postgresql+psycopg://vali_mail:vali_mail_dev@localhost:5432/vali_mail
AUTO_CREATE_SCHEMA=false
DB_POOL_SIZE=5
DB_MAX_OVERFLOW=10
```

**Explanation**

- `DATABASE_URL` — SQLAlchemy URL; `+psycopg` selects Psycopg 3
- `AUTO_CREATE_SCHEMA=false` — production discipline: schema comes from migrations only
- Pool settings — how many DB connections each API process may hold

---

### Step 4 — Run migrations (create tables)

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
python -m alembic upgrade head
# or: .\scripts\migrate.ps1
```

This applies `alembic/versions/20241202_0001_initial_schema.py` and creates:

- `bulk_jobs`
- `verifications` (+ FK, check constraints, indexes)

Check:

```powershell
python -m alembic current
```

---

### Step 5 — Start API and confirm DB health

```powershell
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open http://localhost:8000/health — expect:

```json
{
  "status": "healthy",
  "database": "postgresql",
  "database_ok": true
}
```

If `database_ok` is false, Postgres is down or `DATABASE_URL` is wrong.

---

### Step 6 — (Optional) Inspect with a GUI

Connect any Postgres client:

| Field | Local Docker value |
|-------|--------------------|
| Host | `localhost` |
| Port | `5432` |
| User | `vali_mail` |
| Password | `vali_mail_dev` |
| Database | `vali_mail` |

Tools: pgAdmin, DBeaver, TablePlus, VS Code PostgreSQL extension.

---

## Schema design (professional)

### `bulk_jobs`

Tracks CSV bulk verification jobs.

| Column | Purpose |
|--------|---------|
| `id` (UUID string PK) | Stable job id returned to clients |
| counters | `total`, `processed`, status rollups |
| `status` | pending → running → completed/failed |
| `result_filename` | Path/key of result CSV |
| timestamps | `created_at`, `completed_at` |

**Constraints / indexes**

- Check: status ∈ allowed set
- Index `(status, created_at)` for ops queues

### `verifications`

One row per verified email (single or bulk).

| Column | Purpose |
|--------|---------|
| `id` BigInteger | Scales past 2B rows |
| emails | `original_email`, `normalized_email` |
| decision | `status`, `score`, `risk` |
| signal flags | syntax/domain/mx/disposable/role/smtp/catch_all |
| `details` **JSONB** | Full checks, gates, enrichment (queryable on PG) |
| `bulk_job_id` | FK → `bulk_jobs.id` ON DELETE SET NULL |

**Constraints / indexes**

- Checks on `status`, `risk`, `score` range 0–100
- Indexes on email, status, created_at, `(status, created_at)`, FK

### Why JSONB for `details`?

Stores explainability payload without dozens of sparse columns. On PostgreSQL you can later add GIN indexes / expressions if you need to query inside JSON.

---

## Connection pooling (explained)

Each API process opens a **pool** of TCP connections to Postgres:

```text
pool_size=5        baseline connections kept ready
max_overflow=10    burst extra connections
pool_timeout=30    seconds to wait for a free conn
pool_recycle=1800  refresh connections before server closes them
pool_pre_ping=true test connection before use (survives DB restarts)
```

With 2 Uvicorn workers ≈ up to `2 * (5+10)` connections — size `max_connections` on Postgres accordingly.

---

## Migrations workflow (day-to-day)

1. Change `app/models.py`
2. Generate revision:

```powershell
python -m alembic revision --autogenerate -m "add_users_table"
```

3. Review the generated file under `alembic/versions/` (never blind-apply)
4. Apply:

```powershell
python -m alembic upgrade head
```

5. Deploy: run migrations **before** or as a release job, then start API

Rollback:

```powershell
python -m alembic downgrade -1
```

---

## Migrating old SQLite data (optional)

If you have `email_validator.db` with demo rows you care about:

1. Export CSV from SQLite / history UI  
2. Or one-off script: read SQLite with SQLAlchemy, write Postgres  
3. Prefer fresh Postgres for production cutover unless data is critical  

POC demo data is usually disposable.

---

## Production checklist

- [ ] Managed Postgres (Neon/RDS/Cloud SQL) or Fly Postgres
- [ ] Strong password; SSL (`sslmode=require`)
- [ ] Least-privilege DB user (no superuser for the app)
- [ ] Automated backups + one restore drill
- [ ] `AUTO_CREATE_SCHEMA=false`
- [ ] Migrations in CI/CD release pipeline
- [ ] Monitor connections, slow queries (`log_min_duration_statement`)
- [ ] Plan `org_id` multi-tenant columns before public signup (see PRD)

---

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| `connection refused` | `docker compose up -d` or fix host/port |
| `password authentication failed` | Match user/pass in URL to Compose env |
| `database "vali_mail" does not exist` | Recreate volume / check POSTGRES_DB |
| Health `database_ok: false` | URL wrong or DB still starting — wait for healthy |
| Tests fail against Postgres | Tests should use SQLite via `conftest.py` |
| `alembic` can’t find app | Run commands from `backend/` with venv active |

---

## Related files

| Path | Role |
|------|------|
| `docker-compose.yml` | Local Postgres 16 |
| `backend/app/models.py` | ORM schema |
| `backend/app/database.py` | Engine + pool + health probe |
| `backend/alembic/` | Migrations |
| `backend/scripts/migrate.ps1` | One-shot migrate on Windows |
| `backend/.env.example` | Canonical env template |
