# API — Vali-Mail

Base URL (local): `http://localhost:8000`  
Base URL (prod): `https://<api-host>`  
Interactive docs: `GET /docs` (Swagger), `GET /redoc`  
OpenAPI: `GET /openapi.json`

Version prefix for product APIs: **`/api/v1`**

---

## 1. Conventions

| Topic | Rule |
|-------|------|
| Format | JSON request/response (except CSV upload/download) |
| Time | UTC ISO-8601 datetimes |
| Errors | `{ "detail": string \| string[] }` (+ `request_id` on 500) |
| Rate limit | HTTP 429 + `Retry-After` + `retry_after_seconds` |
| Tracing | Echo `X-Request-ID`; clients may send one |
| Auth (prod) | `Authorization: Bearer <api_key>` (planned) |

Status enums:

- Verification: `valid` | `invalid` | `risky` | `unknown`
- Risk: `low` | `medium` | `high` | `unknown`
- SMTP: `accepted` | `rejected` | `unknown` | `blocked` | `timeout` | `skipped`
- Send recommendation: `safe_to_send` | `do_not_send` | `caution`

`valid` is a heuristic, not proof of inbox existence or delivery. A `valid`
result requires valid syntax, a working mail route, a confident SMTP recipient
acceptance, and a negative catch-all probe. If the recipient cannot be
confirmed because SMTP is unknown, blocked, skipped, or timed out, the result
is `unknown` (or `risky` when a separate risk signal applies) and the
recommendation is `caution`. Only a confident SMTP mailbox rejection is used
as evidence for an invalid mailbox; timeouts are never treated as proof that an
address is invalid.

Scores are weighted explainability scores, not calibrated probabilities.
Enrichment is deliberately conservative: provider names are populated only
when the MX host matches a recognized provider, and names inferred from a
delimited email local-part are estimates, not verified identity data.
Disposable, role-based, or catch-all addresses remain `risky` even if an SMTP
server accepts a recipient. No remote SMTP check can guarantee that a message
will be delivered or that a mailbox owner controls the address; use confirmed
opt-in when proof of ownership is required.

---

## 2. Health

### `GET /health`

```json
{
  "status": "healthy",
  "service": "vali-mail",
  "version": "1.1.0",
  "smtp_check_enabled": true,
  "environment": "production"
}
```

### `GET /`

Service metadata + links to docs/health.

---

## 3. Verification

### `POST /api/v1/verify`

**Body**

```json
{ "email": "user@example.com" }
```

**Response (shape)** — `VerifyResponse`

- Identity: `email`, `normalized_email`, `account`, `domain`
- Decision: `status`, `sub_status`, `score`, `risk`, `send_recommendation`
- Enrichment: `free_email`, `did_you_mean`, `domain_age_days`, `smtp_provider`, `mx_found`, `mx_record`, `firstname`, `lastname`
- Evidence: `checks` (syntax, domain, mx, disposable, role_based, smtp, catch_all)
- Explainability: `score_reasons[]`, `verification_gates[]`
- `verified_at`

**Errors:** `422` validation, `429` rate limit, `500` unexpected

---

## 4. Bulk

### `POST /api/v1/bulk`

- `multipart/form-data` with CSV file
- Limits (config): `bulk_max_rows` (50,000), `bulk_max_file_mb` (25)
- Addresses are validated concurrently (40 workers by default, configurable via `max_network_concurrency`) and persisted in batches.
- Optional RDAP domain-age lookups are skipped for bulk rows to avoid one third-party request per address.
- DNS results are briefly cached per domain, and conclusive catch-all results per domain/MX route, to avoid repeating the same network probes during large lists. Transient DNS/catch-all results are not cached.
- Domains with at least 20 uploaded addresses get one shared DNS/catch-all precheck. If a random recipient is accepted, per-address SMTP probing is skipped and those rows are marked `risky` because mailbox existence is unconfirmed.

**Response**

```json
{
  "job_id": "uuid",
  "status": "pending",
  "total": 90,
  "unique_total": 90,
  "duplicates_removed": 10,
  "message": "..."
}
```

### `GET /api/v1/bulk/{job_id}`

Progress + counters + `progress_percent` + `download_ready`.

### `GET /api/v1/bulk/{job_id}/download`

CSV download when complete.

---

## 5. History & stats

### `GET /api/v1/history`

Query params: pagination (`limit`, `offset` / page — see router).  
Returns list of recent verifications.

### `GET /api/v1/stats`

Dashboard aggregates (totals by status, etc.).

---

## 6. Services suite

Prefix: `/api/v1/services`

| Method | Path | Body | Purpose |
|--------|------|------|---------|
| POST | `/server-test` | `{ "domain" }` | SPF/DKIM/DMARC-oriented auth check |
| POST | `/dmarc` | `{ "domain" }` | DMARC monitor |
| POST | `/blacklist` | `{ "target" }` | Blacklist signals |
| POST | `/finder` | `{ first_name, last_name, domain }` | Candidate emails |
| POST | `/activity` | `{ "email" }` | Activity estimate from validation signals |

All return JSON; `400` when domain/input invalid (`ok: false` mapped to HTTP error where applicable).

---

## 7. Error model

| Code | When |
|------|------|
| 400 | Domain/service input invalid |
| 422 | Pydantic/body validation |
| 429 | Rate limit exceeded |
| 404 | Unknown job id (bulk) |
| 500 | Unhandled; includes `request_id` |

Example 429:

```json
{
  "detail": "Rate limit exceeded. Please retry in a minute.",
  "retry_after_seconds": 12
}
```

Headers: `Retry-After: 12`

---

## 8. CORS

Allowed origins from:

- `FRONTEND_ORIGIN`
- `FRONTEND_ORIGINS` (comma-separated)
- localhost Vite defaults in code

Exposed headers: `X-Request-ID`, `X-Response-Time-ms`, `Retry-After`

---

## 9. Production API roadmap

1. **Auth** — API keys / JWT on all `/api/v1/*` except health
2. **Idempotency-Key** for verify (optional)
3. **Webhooks** — `bulk.completed`, `quota.exceeded`
4. **Versioning** — keep `/v1` stable; add `/v2` only for breaking changes
5. **OpenAPI** — publish public docs site; redact internal fields if needed
6. **SDKs** — thin TypeScript + Python clients generated from OpenAPI

---

## 10. Example (PowerShell)

```powershell
curl -X POST https://vali-mail-api.fly.dev/api/v1/verify `
  -H "Content-Type: application/json" `
  -H "Authorization: Bearer YOUR_KEY" `
  -d "{\"email\": \"hello@example.com\"}"
```

Frontend sets base URL via `VITE_API_BASE_URL` (no trailing slash).
