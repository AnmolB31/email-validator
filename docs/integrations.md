# Integrations — Vali-Mail

## 1. Integration philosophy

Vali-Mail stays valuable offline (local lists + DNS + SMTP). Integrations are **optional amplifiers**: billing, storage, messaging, CRMs, ESPs, and observability. Prefer webhook + REST patterns; avoid hard vendor lock-in inside the validation core.

---

## 2. Current first-party integrations (built-in)

| Integration | Type | Notes |
|-------------|------|-------|
| DNS resolvers | System / dnspython | Domain + MX + TXT (SPF/DMARC) |
| SMTP MX hosts | Outbound :25 | Best-effort probes |
| Disposable domain list | Local data file | Periodic refresh process planned |
| Role prefix list | Local data file | |

No paid mailbox API required for core POC features.

---

## 3. Hosting & DevOps integrations

| Provider | Role | Docs |
|----------|------|------|
| GitHub | Source, CI, PRs | setup / plan |
| Netlify / Cloudflare Pages / Vercel | Frontend CDN | DEPLOY.md |
| Fly.io / Render / Railway | API host | DEPLOY.md |
| Turso / Neon / RDS | Database | database.md |
| S3 / R2 / GCS | CSV object storage | planned |
| Upstash Redis | Cache + rate limit | planned |
| Sentry | Errors | planned |
| Better Stack / Checkly | Uptime | planned |

---

## 4. Product integrations (roadmap)

### 4.1 Webhooks (outbound)

Events:

- `verification.completed` (optional high-value)
- `bulk.completed`
- `bulk.failed`
- `quota.threshold`
- `invoice.paid` (billing)

Security: HMAC signature header, retry with exponential backoff, disable on repeated 4xx.

### 4.2 CRM / data tools

| System | Use | Direction |
|--------|-----|-----------|
| HubSpot | Verify contacts on create | Inbound webhook / sync job |
| Salesforce | Lead cleanse | Apex/Flow → Vali-Mail API |
| Sheets / Airtable | Bulk via CSV or Zapier | Bidirectional file |
| Segment | Track product analytics | Outbound |

### 4.3 ESP / outreach

| System | Use |
|--------|-----|
| Instantly / Smartlead / Outreach | Pre-send verification |
| SendGrid / SES / Mailgun | Suppress invalids before campaign |
| Warmup vendors | Feed only `safe_to_send` |

Pattern: customer stores Vali-Mail API key in ESP; ESP calls `/verify` or bulk.

#### Email Activity (engagement telemetry)

Real opens/clicks/replies come from your ESP, not from SMTP probes.

1. **Send** campaigns through SendGrid / SES / Mailgun / etc.
2. **Point ESP event webhooks** at `POST /api/v1/webhooks/engagement`  
   Auth: `Authorization: Bearer <ENGAGEMENT_WEBHOOK_SECRET>`  
   Body example:
   ```json
   {
     "events": [
       { "email": "a@b.com", "event_type": "open", "source": "sendgrid" },
       { "email": "a@b.com", "event_type": "click", "source": "sendgrid" }
     ]
   }
   ```
3. **Score** via `POST /api/v1/services/activity` which aggregates stored events.

POC modes (`ACTIVITY_PROVIDER` env):

| Value | Behavior |
|-------|----------|
| `heuristic` | Mailbox-quality estimate only |
| `demo_esp` | Simulated opens/clicks for presentations |
| `blended` (default) | Demo/real ESP telemetry + mailbox heuristic |

Production upgrade: map vendor webhook payloads (SendGrid Event Webhook, SNS, Mailgun) into the same `events[]` shape — keep Vali-Mail’s contract stable.

### 4.4 Auth & billing

| System | Use |
|--------|-----|
| Clerk / Auth0 / Supabase Auth | UI login |
| Stripe | Plans, metered verifies |
| Customer.io / Loops | Lifecycle email |

---

## 5. Integration contract template

For each new integration, document:

1. **Owner** + on-call
2. **Auth method** (OAuth / API key / HMAC)
3. **Data flowed** (PII? retention?)
4. **Failure mode** (fail open vs closed)
5. **Idempotency**
6. **Rate limits**
7. **Sandbox credentials**
8. **Runbook link** in `debugging.md`

---

## 6. Zapier / Make (no-code)

Suggested zaps:

1. New CRM contact → Vali-Mail verify → update contact property `email_status`
2. Google Drive CSV → Vali-Mail bulk → Slack “job done” + Drive result file
3. Stripe new subscription → provision API key (via internal admin API)

---

## 7. Analytics

| Event | Properties |
|-------|------------|
| `verify_submitted` | source=ui\|api |
| `verify_completed` | status, score_bucket |
| `bulk_uploaded` | rows |
| `bulk_completed` | duration_ms |
| `api_key_created` | | 

Prefer privacy-friendly analytics; avoid full raw emails in third-party analytics.

---

## 8. Enablement checklist

- [ ] Integration listed here with owner
- [ ] Secrets only in vault
- [ ] Staging end-to-end path
- [ ] Error alerts routed
- [ ] Customer docs snippet (how to connect)
- [ ] Off-boarding steps (revoke keys)
