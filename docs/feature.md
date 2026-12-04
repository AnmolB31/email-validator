# Features — Vali-Mail

Status legend: **Live** (in POC) · **Beta** (partial) · **Planned** · **Future**

---

## 1. Core validation

| Feature | Status | Notes |
|---------|--------|-------|
| Single email verify | Live | `POST /api/v1/verify` + `/verify` UI |
| Explainable score + reasons | Live | `scoring.py` |
| Verification gates | Live | Required/optional pass flags |
| Send recommendation | Live | heuristic likely-deliverable / caution / do-not-send |
| Syntax check | Live | |
| DNS / domain check | Live | |
| MX discovery | Live | hosts in response |
| Disposable detection | Live | local list |
| Role-based detection | Live | prefix list |
| SMTP probe | Live | best-effort; provider policy |
| Catch-all heuristic | Live | |
| Enrichment (provider, free email, did-you-mean, name guess) | Live | |
| Result persistence | Live | `verifications` table |
| Verify result cache (TTL) | Planned | Redis/Postgres |

---

## 2. Bulk & history

| Feature | Status | Notes |
|---------|--------|-------|
| CSV upload | Live | row/size limits |
| Deduplicate emails | Live | unique_total / duplicates_removed |
| Job progress polling | Live | |
| Result CSV download | Live | |
| History list | Live | |
| Dashboard stats + charts | Live | |
| Background workers | Planned | |
| Webhook on completion | Planned | |
| 10k–100k row jobs | Future | needs workers + storage |

---

## 3. Services suite

| Feature | Status | UI path | API |
|---------|--------|---------|-----|
| Email Validation | Live | `/verify` | `/api/v1/verify` |
| Email Scoring | Live | `/services/scoring` | verify-based |
| Email Finder | Live | `/services/finder` | `/services/finder` |
| Email Activity | Live | `/services/activity` | Heuristic + demo/real ESP telemetry |
| Engagement webhook | Live | `POST /webhooks/engagement` | Ingest opens/clicks/replies |
| Email Warmup planner | Live | `/services/warmup` | UI guidance |
| Inbox Placement simulator | Live | `/services/placement` | simulated signals |
| Email Server Testing | Live | `/services/server-test` | `/services/server-test` |
| Blacklist Monitor | Live | `/services/blacklist` | `/services/blacklist` |
| DMARC Monitor | Live | `/services/dmarc` | `/services/dmarc` |
| Deliverability Dashboard | Live | `/services/deliverability` | composed UI |

---

## 4. Platform / UX

| Feature | Status | Notes |
|---------|--------|-------|
| Light / dark theme | Live | |
| Responsive layout | Live | |
| In-app API docs page | Live | `/api-docs` |
| OpenAPI Swagger | Live | `/docs` |
| Health endpoint | Live | `/health` |
| Request IDs | Live | middleware |
| Rate limiting | Live | in-memory |
| Marketing landing | Planned | brand-first |
| Custom domain | Planned | Netlify/Fly DNS |

---

## 5. Security & accounts

| Feature | Status | Notes |
|---------|--------|-------|
| CORS allowlist | Live | |
| Security headers | Live | nosniff, frame deny, etc. |
| User auth (JWT login/register) | Live | |
| Distinct sessions per login | Live | `auth_sessions` + jti revoke |
| Roles admin / user | Live | RBAC on API + UI |
| Per-user data isolation | Live | Privacy-first scoping |
| PII encryption at rest | Live | Fernet + blind index |
| Per-user credit wallet | Live | Hard stop at 0 (HTTP 402) |
| Named plans (Free→Business) | Live | Admin assign + monthly refill |
| Fair billing (unknown free) | Live | Verify + bulk refund |
| Per-user service grants | Live | Admin enables product services |
| Admin provider console | Live | Monitoring / Users / Plans / Analytics / Queries |
| Admin blocked from product suite | Live | Admins are providers, not consumers |
| Admin credit top-up / packs | Live | `/admin/plans` |
| Admin user management | Live | `/admin/users` + service grants |
| API keys | Planned | |
| Org / team roles | Future | |
| Audit log | Planned | |
| PII retention controls | Planned | |

---

## 6. Integrations & ops

| Feature | Status | Notes |
|---------|--------|-------|
| Free public deploy path | Live | DEPLOY.md |
| Postgres support | Planned | |
| Object storage CSVs | Planned | |
| Sentry / error tracking | Planned | |
| Stripe billing | Future | |
| CRM / ESP connectors | Future | see integrations.md |
| MCP ops connectors | Planned | mcp-connections.md |

---

## 7. Feature flags (recommended production pattern)

```text
FF_SMTP_ENABLED
FF_BULK_ENABLED
FF_SERVICES_FINDER
FF_AUTH_REQUIRED
FF_VERIFY_CACHE
```

Start with env-based flags; graduate to LaunchDarkly/Unleash if needed.

---

## 8. Acceptance examples

**Verify invalid syntax**

- Given `not-an-email`
- Expect status `invalid`, score `0`, clear syntax reason

**Bulk demo**

- Upload `samples/demo_emails.csv`
- Expect progress → completed → downloadable CSV with statuses

**CORS**

- FE origin allowed → success
- Random origin → browser blocks
