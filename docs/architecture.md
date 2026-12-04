# Architecture — Vali-Mail

## 1. Overview

Vali-Mail is a classic **SPA + REST API + relational DB** product. The POC runs FastAPI + SQLite + React. Production keeps the same boundaries but hardens hosting, persistence, auth, and async work.

```
                    ┌──────────────────────┐
   Users / Browsers │  CDN / Netlify FE    │
                    └──────────┬───────────┘
                               │ HTTPS JSON
                    ┌──────────▼───────────┐
                    │  API Gateway / TLS   │
                    │  FastAPI (Uvicorn)   │
                    │  rate limit · CORS   │
                    └──┬───────┬───────┬───┘
                       │       │       │
              ┌────────▼─┐ ┌───▼────┐ ┌▼──────────┐
              │ Postgres │ │ Redis  │ │ Object     │
              │ (data)   │ │ cache/ │ │ storage   │
              │          │ │ queue  │ │ CSV files │
              └──────────┘ └───┬────┘ └───────────┘
                               │
                         ┌─────▼─────┐
                         │ Workers   │
                         │ bulk jobs │
                         └───────────┘
```

## 2. Current (POC) topology

```
Browser (Vite :5173)
    → FastAPI (:8000)
        → SQLAlchemy pool → PostgreSQL 16 (Alembic schema)
        → DNS (dnspython)
        → SMTP :25 (best-effort)
        → local uploads/ + results/
```
SQLite is retained only for fast unit tests (`tests/conftest.py`).

Modules:

| Area | Path |
|------|------|
| API routers | `backend/app/api/*` |
| Validation pipeline | `backend/app/services/validator.py` + check modules |
| Scoring | `backend/app/services/scoring.py` |
| Deliverability tools | `backend/app/services/deliverability.py` |
| Middleware | `backend/app/middleware.py` |
| UI pages | `frontend/src/pages/*` |
| API client | `frontend/src/api/*` |

## 3. Recommended production topology

### Tier A — Early public beta (low cost)

| Concern | Choice |
|---------|--------|
| Frontend | Netlify / Cloudflare Pages |
| API | Fly.io (Docker) |
| DB | PostgreSQL (Neon / Fly Postgres) |
| Files | Volume or R2/S3 |
| Auth | API keys (header) + simple admin login |
| Observability | Fly logs + Sentry |

### Tier B — Growth

| Concern | Choice |
|---------|--------|
| Frontend | Same CDN |
| API | 2+ Fly/Cloud Run instances behind LB |
| DB | Managed Postgres (Neon / RDS / Cloud SQL) |
| Cache | Redis (Upstash) for rate limits + verify cache |
| Jobs | Redis queue + worker process for bulk |
| Files | S3-compatible bucket |
| Auth | JWT + API keys + org roles |
| Observability | OpenTelemetry → Grafana/Datadog + Sentry |

### Tier C — Scale

- Horizontal API pods
- Dedicated worker fleet for SMTP-heavy jobs
- Read replicas for history/stats
- WAF + bot protection
- Regional egress strategy for SMTP reputation
- Multi-tenant isolation (schema or row-level)

## 4. Validation pipeline

```
email
  → normalize
  → syntax
  → domain DNS
  → MX
  → disposable list
  → role prefix
  → SMTP (provider policy aware)
  → catch-all heuristic
  → enrichment metadata
  → scoring + gates + recommendation
  → persist Verification row
```

Principles:

- Fail closed on syntax; fail honest on network (Unknown, not fake Valid)
- Major mailbox providers: SMTP treated as low-confidence (policy module)
- Scoring is explainable (`score_reasons`)

## 5. Bulk processing

**POC:** request thread / background task writes progress to `bulk_jobs` + result CSV on disk.

**Production:**

1. API accepts upload → stores object → enqueues job id
2. Worker pulls job → verifies with concurrency limits → writes rows
3. Client polls `GET /bulk/{id}` or receives webhook
4. Download via signed URL

## 6. Frontend architecture

- React Router SPA
- Theme context
- Typed API client (`VITE_API_BASE_URL`)
- Pages call REST; no direct DB access
- Build-time env only for public config (never secrets)

## 7. Cross-cutting concerns

| Concern | POC | Production |
|---------|-----|------------|
| CORS | `FRONTEND_ORIGIN(S)` | Explicit allowlist only |
| Rate limit | In-memory middleware | Redis sliding window per key/IP |
| Request ID | Middleware header | Propagate to logs + traces |
| Config | pydantic-settings `.env` | Host secrets + config service |
| Migrations | `create_all` | Alembic |
| Secrets | local `.env` | Fly/Render secrets, never git |

## 8. Scaling levers

1. **Vertical** — more CPU/RAM for SMTP concurrency
2. **Cache** — memoize verify results by normalized email + policy version
3. **Async** — move bulk + slow SMTP off request path
4. **Horizontal** — stateless API + shared Postgres/Redis
5. **Egress** — dedicated IPs for SMTP reputation (advanced)

## 9. Failure domains

| Failure | User impact | Mitigation |
|---------|-------------|------------|
| API down | App unusable | Multi-instance + health checks |
| DB down | Writes fail | Managed DB + backups |
| DNS resolver issues | Domain/MX unknown | Retry + fallback resolvers |
| SMTP blocked | Unknown SMTP | Honest status; other signals still work |
| FE CDN outage | UI down | Multi-CDN or status comms |

## 10. Deployment units

1. `frontend` static assets
2. `api` container (`backend/Dockerfile`)
3. `worker` container (future, same image different CMD)
4. `migrate` job (Alembic)
5. Infrastructure: DNS, TLS, secrets, volume/bucket, DB

See also: `../DEPLOY.md`, `setup.md`, `plan.md`.
