# PRD — Vali-Mail

**Product:** Vali-Mail  
**Type:** B2B SaaS email validation & deliverability toolkit  
**Status:** POC complete → Production MVP planned  
**Owner:** Product / Engineering  

---

## 1. Problem

Sales, growth, and marketing teams lose money and domain reputation when they send to bad emails (bounces, role accounts, disposable domains). Commercial validators are expensive; regex-only tools are unsafe. Teams need a transparent, multi-signal validator they can run as a product with API + UI.

## 2. Vision

Become a trusted, explainable email quality platform: verify single and bulk addresses, expose deliverability helpers, and provide a developer-grade API — hosted on the public internet with clear accuracy bounds.

## 3. Goals

| Goal | Metric |
|------|--------|
| Public shareable product URL | Live HTTPS site |
| Multi-signal verification | Syntax, DNS/MX, disposable, role, SMTP, catch-all, score |
| Bulk workflows | CSV upload → progress → download |
| API-first | OpenAPI + stable `/api/v1` |
| Production readiness | Auth, persistent DB, monitoring, scale path |
| Cost-aware launch | Start on free/low-cost hosts; scale vertically then horizontally |

## 4. Non-goals (v1 production)

- Guaranteeing 100% mailbox existence (impossible without provider partnerships)
- Replacing ESP sending platforms
- Full CRM suite
- Paid mailbox-existence APIs as a hard dependency for MVP

## 5. Personas

1. **Growth marketer** — cleans lists before campaigns; uses UI bulk upload.
2. **Sales ops** — verifies leads one-by-one; cares about score + recommendation.
3. **Developer** — integrates `/verify` into signup / CRM sync; needs API keys.
4. **Deliverability engineer** — uses SPF/DKIM/DMARC, blacklist, placement tools.

## 6. User journeys

### 6.1 Single verify
Enter email → see status, score, gates, enrichment → decide send/caution/block.

### 6.2 Bulk clean
Upload CSV → job progress → download enriched CSV → archive in history.

### 6.3 API integration
Create API key → `POST /api/v1/verify` → map status to app business rules.

### 6.4 Domain health
Enter domain → SPF/DKIM/DMARC + blacklist signals → fix auth before warm-up.

## 7. Functional requirements

### Must (MVP production)

- FR-1 Single email verification with explainable score and reasons
- FR-2 Bulk CSV jobs with status polling and result download
- FR-3 Dashboard stats + verification history
- FR-4 Services suite endpoints (finder, activity, auth/DMARC/blacklist)
- FR-5 Health endpoint and OpenAPI docs
- FR-6 CORS, rate limiting, security headers
- FR-7 Persistent storage for verifications and jobs
- FR-8 Authentication for API and protected UI areas (planned for prod cutover)

### Should

- FR-9 Result caching for repeated emails (TTL)
- FR-10 Webhooks on bulk job completion
- FR-11 Team workspaces and usage quotas
- FR-12 Soft delete / retention policy for PII emails

### Could

- FR-13 Billing (Stripe)
- FR-14 SSO (SAML/OIDC)
- FR-15 Real-time inbox placement panels (partner seed networks)

## 8. Non-functional requirements

| Area | Target |
|------|--------|
| Availability | 99.5% MVP → 99.9% scale |
| Latency (p95 single verify, no SMTP) | < 800 ms |
| Latency (with SMTP) | < 5 s typical |
| Bulk | 1k rows MVP → 50k+ with workers |
| Security | TLS everywhere; secrets in vault; least privilege |
| Privacy | Emails treated as PII; retention controls |
| Observability | Structured logs, request IDs, error tracking |

## 9. Success metrics

- Time-to-first-verify for new user < 2 minutes
- API error rate < 1% (non-4xx validation)
- Bulk job success rate > 98%
- NPS / qualitative: “score reasons are understandable”
- Zero secret leaks in git / client bundles

## 10. Risks & mitigations

| Risk | Mitigation |
|------|------------|
| SMTP port 25 blocked in cloud | Provider policy + honest Unknown; optional relay/VPS path |
| SQLite concurrency limits | Move to Postgres before multi-instance |
| Cold starts on free hosts | Keep-alive or paid always-on; UX timeout messaging |
| Abuse (scraping / spam probing) | Auth, rate limits, quotas, WAF |
| Overclaiming accuracy | UI + API disclaimers; never fake SMTP accept |

## 11. Launch checklist (product)

- [ ] Public URL + marketing one-pager
- [ ] Pricing page (even if free tier only)
- [ ] Terms / privacy (email PII)
- [ ] Status page or health badge
- [ ] Support channel (email / Discord)

## 12. Open questions

1. Free tier daily verify cap?
2. Self-serve API keys at signup or invite-only?
3. Region of data residency (IN / EU / US)?
4. Keep SQLite on Fly volume for early beta, or Postgres from day one?
