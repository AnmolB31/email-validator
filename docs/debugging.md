# Debugging & Runbooks — Vali-Mail

## 1. First principles

1. Capture **`X-Request-ID`** from the failing response
2. Reproduce on staging with the same payload
3. Check `/health` before deep diving
4. Prefer logs over guessing SMTP outcomes
5. Never “fix” accuracy by forcing Valid when signals are Unknown

---

## 2. Local debug toolkit

| Tool | Use |
|------|-----|
| API logs (uvicorn) | Stack traces, startup config |
| Browser DevTools Network | CORS, 429, payload |
| Swagger `/docs` | Manual API calls |
| SQLite viewer / CLI | Inspect `verifications`, `bulk_jobs` |
| `pytest -q` | Confirm regressions |

Backend logging format (startup):

```text
%(asctime)s %(levelname)s [%(name)s] %(message)s
```

Logger name: `vali-mail`.

---

## 3. Symptom → diagnosis

### 3.1 Frontend calls localhost in production

**Cause:** `VITE_API_BASE_URL` missing/wrong at **build** time.  
**Fix:** Set Netlify env → clear cache → redeploy frontend.

### 3.2 CORS errors

**Cause:** FE origin not in `FRONTEND_ORIGIN` / `FRONTEND_ORIGINS`.  
**Fix:** Update API secrets; redeploy API; confirm exact scheme/host (no trailing slash mismatch).

### 3.3 First load very slow / timeout

**Cause:** Free host cold start.  
**Fix:** Wait 30–60s; add keep-alive ping; upgrade to always-on.

### 3.4 HTTP 429 looping

**Cause:** Rate limit; client ignoring `Retry-After`.  
**Fix:** Back off using header; raise limit only with auth/quotas in place.

### 3.5 Bulk total wrong / stuck

**Checks:**

- Job `status` / `error_message` in DB
- Upload size and row limits
- Disk full on uploads/results or volume
- Worker crashed mid-job (prod)

POC: restart API and inspect `bulk_jobs` row.

### 3.6 SMTP always unknown / blocked

**Cause:** Cloud egress blocks :25 or provider greylisting.  
**Expected:** status may be Unknown; other checks still run.  
**Debug:** Read `checks.smtp.reason`; confirm `SMTP_CHECK_ENABLED`; test from network that allows :25 if needed.

### 3.7 Database locked / reset

**SQLite locked:** concurrent writers — move to Postgres before multi-instance.  
**Data missing after redeploy:** ephemeral disk — use Fly volume / hosted DB.

### 3.8 422 validation with empty detail

**Cause:** historic edge case on empty error list — guarded in handler.  
**Fix:** Ensure latest `main.py` validation handler deployed.

### 3.9 500 with request_id

**Action:** Grep logs for `request_id=...`; fix root exception; add test.

---

## 4. Production runbooks

### R1 — API down

1. Hit `/health` from multiple networks
2. Check host dashboard (Fly/Render) for crash loops
3. Inspect latest deploy diff
4. Rollback to last known good image
5. Verify FE error state messaging

### R2 — Elevated 5xx

1. Sentry/issue group top offenders
2. Correlate with deploy time / traffic spike
3. Feature-flag disable failing path if needed (bulk/SMTP)
4. Hotfix + postmortem

### R3 — Suspected abuse

1. Identify top IPs / API keys by volume
2. Tighten rate limits; revoke keys
3. Block at edge/WAF
4. Audit recent bulk downloads

### R4 — PII deletion request

1. Authenticate requester
2. Delete `verifications` + related bulk artifacts for tenant/email
3. Purge object storage CSV keys
4. Confirm backups TTL policy

---

## 5. Useful queries (SQLite examples)

```sql
SELECT status, COUNT(*) FROM verifications GROUP BY status;
SELECT id, status, processed, total, error_message FROM bulk_jobs ORDER BY created_at DESC LIMIT 20;
SELECT id, original_email, status, score, created_at FROM verifications ORDER BY id DESC LIMIT 50;
```

Postgres: same SQL in managed console / `psql`.

---

## 6. Debug checklist before asking for help

- [ ] `/health` output pasted (no secrets)
- [ ] Request ID
- [ ] Exact email/domain under test (or redacted)
- [ ] FE URL + API URL
- [ ] Timestamp (UTC)
- [ ] Recent deploy? env change?
- [ ] Browser console errors screenshot/text

---

## 7. Observability targets

| Signal | Tooling |
|--------|---------|
| Logs | Host log drain → Better Stack / Loki |
| Traces | OpenTelemetry → Grafana Tempo |
| Errors | Sentry |
| Metrics | Request rate, latency p95, 429 count, bulk queue depth |
| Uptime | External check on `/health` + FE homepage |

Always index by `request_id` and `job_id`.

---

## 8. Known POC limitations (not bugs)

- In-memory rate limiter is per instance (not shared)
- SQLite not for multi-writer horizontal scale
- SMTP accuracy is best-effort, especially on major providers
- Free hosts may sleep
- Auth not enabled yet — protect exposure accordingly

Track permanent fixes in `plan.md`.
