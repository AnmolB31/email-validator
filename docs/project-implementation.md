# Project Implementation — Vali-Mail

## 1. Repository layout

```text
email-validator-poc/
├── backend/
│   ├── app/
│   │   ├── api/           # FastAPI routers (verify, bulk, history, stats, services)
│   │   ├── services/      # Validation pipeline + deliverability helpers
│   │   ├── data/          # Disposable/role lists, static data
│   │   ├── main.py        # App factory, CORS, exception handlers
│   │   ├── config.py      # pydantic-settings
│   │   ├── database.py    # Engine + sessions
│   │   ├── models.py      # SQLAlchemy models
│   │   ├── schemas.py     # Pydantic DTOs
│   │   └── middleware.py  # Request ID, security headers, rate limit
│   ├── tests/
│   ├── uploads/ results/  # Runtime artifacts (gitignored ideally)
│   ├── Dockerfile
│   ├── fly.toml
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── api/           # HTTP clients
│   │   ├── components/
│   │   ├── layouts/
│   │   ├── pages/         # Dashboard, Verify, Bulk, History, Services*
│   │   ├── theme/
│   │   ├── data/          # servicesCatalog
│   │   ├── App.tsx
│   │   └── main.tsx
│   ├── netlify.toml
│   ├── package.json
│   └── .env.example
├── samples/               # Demo CSVs
├── docs/                  # This documentation pack
├── DEPLOY.md
└── README.md
```

## 2. Backend implementation map

| Concern | Implementation |
|---------|----------------|
| HTTP API | FastAPI routers under `/api/v1` |
| Validation orchestration | `services/validator.py` |
| Syntax | `syntax_check.py` + email-validator |
| DNS/MX | `dns_check.py` + dnspython |
| Disposable | `disposable_check.py` + local list |
| Role | `role_check.py` + prefix list |
| SMTP | `smtp_check.py` + `provider_policy.py` |
| Catch-all | `catchall_check.py` |
| Score | `scoring.py` |
| Enrichment | `enrichment.py` |
| Persist | `persistence.py` + models |
| Deliverability tools | `deliverability.py` exposed via `api/services.py` |
| Bulk | `api/bulk.py` (parse CSV, job rows, result file) |

### Request lifecycle (verify)

1. Middleware assigns `request_id`, enforces rate limit
2. Router validates body (`VerifyRequest`)
3. Validator runs ordered checks
4. Score + gates computed
5. Row persisted
6. `VerifyResponse` returned

## 3. Frontend implementation map

| Concern | Implementation |
|---------|----------------|
| Routing | `react-router-dom` in `App.tsx` |
| Shell | `AppLayout` + logo + theme toggle |
| Data fetch | `api/client.ts`, `api/services.ts` |
| Types | `types/index.ts` mirroring API |
| Charts | Recharts on Dashboard |
| Theme | `ThemeProvider` CSS variables |

Env:

```env
VITE_API_BASE_URL=http://localhost:8000
```

Built into static assets at build time — rebuild FE when API host changes.

## 4. Coding standards

- Prefer small pure check functions returning structured `{status, reason}`
- Never invent SMTP `accepted` when probe did not succeed
- Keep OpenAPI models in `schemas.py` as source of truth for responses
- UI: one primary CTA per page; status via `StatusBadge`
- Tests required for scoring boundaries and CSV edge cases

## 5. Configuration surface

From `config.py` / env:

| Key | Default | Role |
|-----|---------|------|
| `APP_ENV` | development | logging / behavior flag |
| `FRONTEND_ORIGIN` | http://localhost:5173 | CORS |
| `FRONTEND_ORIGINS` | empty | Extra CORS origins |
| `DATABASE_URL` | sqlite:///./email_validator.db | DB |
| `SMTP_CHECK_ENABLED` | true | Toggle SMTP probes |
| `SMTP_TIMEOUT_SECONDS` | 10 | |
| `DNS_TIMEOUT_SECONDS` | 3 | |
| `BULK_MAX_ROWS` | 1000 | |
| `BULK_MAX_FILE_MB` | 5 | |
| `RATE_LIMIT_PER_MINUTE` | 120 | |
| `APP_VERSION` | 1.1.0 | health/docs |

## 6. Implementation phases (engineering)

See `plan.md` for product roadmap. Engineering order:

1. Stabilize POC contracts (done)
2. Alembic + Postgres adapter
3. Auth middleware + API keys
4. Extract bulk worker
5. Object storage for CSV
6. Redis rate limit + verify cache
7. Observability (Sentry/OTel)
8. Hardening + load tests

## 7. Definition of done (feature)

- [ ] API schema updated
- [ ] UI wired or marked N/A
- [ ] Unit/API tests
- [ ] `feature.md` / `api.md` updated
- [ ] No secrets committed
- [ ] Manual smoke on `/health` + happy path

## 8. Related docs

- Architecture: `architecture.md`
- Setup: `setup.md`
- Testing: `testing.md`
- Security: `authentication-and-security.md`
