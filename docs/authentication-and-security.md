# Authentication & Security — Vali-Mail

## 1. Current posture

| Control | Status |
|---------|--------|
| TLS | Provided by host (Netlify/Fly) in prod |
| CORS allowlist | Yes (`FRONTEND_ORIGIN` / `FRONTEND_ORIGINS`) |
| Rate limiting | In-memory per IP (120/min default) |
| Security headers | `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy` |
| Request IDs | Yes |
| AuthN / AuthZ | **JWT Bearer + roles `admin` / `user`** |
| Secrets management | `.env` local; host secrets for deploy |
| Input validation | Pydantic length limits |

### Auth endpoints

| Method | Path | Access |
|--------|------|--------|
| POST | `/api/v1/auth/register` | Public (creates `user`) |
| POST | `/api/v1/auth/login` | Public |
| GET | `/api/v1/auth/me` | Authenticated |
| GET/POST/PATCH | `/api/v1/admin/users` | Admin only |

All verify / bulk / history / stats / services routes require `Authorization: Bearer <token>`.

### Roles

| Role | Capabilities |
|------|----------------|
| `user` | Own verifications, own bulk jobs, services |
| `admin` | Everything above + all users’ data + user management UI |

Default seeded admin (change in production): `admin@example.com` / `Admin@12345` (`SEED_ADMIN_*` env).

### Multi-user privacy (enforced)

| Control | Behavior |
|---------|----------|
| Unique sessions | Every login gets a new `session_id` + JWT `jti` stored in `auth_sessions` |
| Logout | `POST /api/v1/auth/logout` revokes that session immediately |
| Logout all | `POST /api/v1/auth/logout-all` revokes every session for the user |
| Row isolation | History / stats / bulk scoped to `user_id` (admin PII bypass off by default) |
| Encryption at rest | Emails, reasons, details stored as Fernet ciphertext (`enc:v1:…`) |
| Blind index | HMAC lookup for history search without storing plaintext |
| File isolation | Uploads/results under `uploads/user_{id}/` and `results/user_{id}/` |
| Transit | Use HTTPS in production (TLS). Local HTTP is for laptop demo only |

**Note:** The API must temporarily see plaintext email *during* a verify request to run DNS/SMTP checks. After the response, PII is encrypted in the database — this is encryption in transit (TLS) + at rest, with strict session isolation. Classic browser-only E2E (server never sees email) cannot validate mailboxes.

---

## 2. Target authentication model

### 2.1 Human users (UI)

- Email/password **or** OAuth (Google/GitHub) via Clerk/Auth0/Supabase Auth/custom JWT
- Session: HTTP-only secure cookies **or** short-lived access + refresh tokens
- MFA optional for org admins

### 2.2 Machine users (API)

```http
Authorization: Bearer vm_live_***
```

- Store **hash** of key only (bcrypt/argon2); show prefix `vm_live_ab12`
- Scopes: `verify:write`, `bulk:write`, `history:read`, `services:write`
- Per-org quotas and rate limits keyed by `api_key_id`

### 2.3 Service-to-service

- Separate keys for workers
- No long-lived keys in frontend bundles

---

## 3. Authorization matrix (MVP)

| Role | Verify | Bulk | History | Keys | Billing |
|------|--------|------|---------|------|---------|
| Anonymous | Deny (or tiny demo cap) | Deny | Deny | Deny | Deny |
| Member | Own org | Own org | Own org | Read own | Read |
| Admin | Own org | Own org | Own org | Manage | Manage |
| Owner | Own org | Own org | Own org | Manage | Manage |

Row-level: every `verifications` / `bulk_jobs` row tagged `org_id`.

---

## 4. Threat model (abridged)

| Threat | Impact | Mitigation |
|--------|--------|------------|
| Open relay for SMTP probing | IP reputation burn, abuse | Auth, quotas, anomaly detection |
| Bulk PII scraping via history | Privacy breach | AuthZ, retention, encryption |
| CSRF on cookie sessions | Account abuse | SameSite cookies, CSRF tokens |
| Secrets in git / Vite env | Key leak | Secret scanning; only `VITE_*` public |
| SSRF via domain tools | Cloud metadata probe | Block link-local/metadata IPs; allow public DNS only |
| CSV bombs | DoS | Size/row limits, virus scan optional |
| Dependency compromise | RCE | Lockfiles, audit CI |

---

## 5. Data protection

- Treat emails as **PII**
- TLS in transit; managed DB encryption at rest
- Retention: configurable (e.g. 30/90 days) + delete API
- Logs: prefer hashed/truncated email or request_id correlation
- Backups encrypted; access audited

---

## 6. Application security checklist

### Already in POC
- [x] CORS not `*`
- [x] Rate limit + Retry-After
- [x] Security headers (basic)
- [x] Global exception handler without stack traces to clients
- [x] Upload size/row caps
- [x] CAPTCHA (Cloudflare Turnstile) on sign-up and "forgot password", when `TURNSTILE_SITE_KEY` + `TURNSTILE_SECRET_KEY` are set; the server checks every token with Cloudflare

### Required before broad production
- [ ] Auth on all mutating `/api/v1` routes
- [ ] Redis/distributed rate limit
- [ ] Alembic + least-privilege DB user
- [ ] Security.txt / vulnerability contact
- [ ] Dependency audit in CI (`pip-audit`, `npm audit`)
- [ ] CSP header on frontend
- [ ] HSTS on custom domains
- [ ] WAF / bot protection at edge

---

## 7. Secrets inventory

| Secret | Where |
|--------|-------|
| `DATABASE_URL` | API host secrets |
| `FRONTEND_ORIGIN(S)` | API host (not secret, but env) |
| OAuth client secrets | Auth provider + API secrets |
| API signing keys | API secrets |
| Object storage keys | API + worker |
| Sentry DSN | FE (public) + BE (secret) carefully |
| Stripe keys | BE only |

Never put private keys in `VITE_*`.

---

## 8. Secure deploy rules

1. Separate staging and production projects
2. Rotate keys after any paste into chat/ticket
3. Principle of least privilege for cloud IAM
4. Disable public `/docs` in highest-security mode **or** protect it behind auth
5. Review CORS whenever frontend domain changes

---

## 9. Incident response (security)

1. Revoke compromised API keys
2. Rotate DB credentials
3. Invalidate sessions
4. Inspect `audit_logs` / provider logs
5. Notify affected tenants if PII exposed
6. Postmortem → update this doc

See also: `debugging.md`, `database.md`.
