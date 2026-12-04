# Plan — POC → Live Production

## 1. North star

Ship a **public HTTPS Vali-Mail** that real users can open, verify emails, run bulk jobs, and call via API — with persistent data, auth, monitoring, and a clear path to scale.

---

## 2. Phased roadmap

### Phase 0 — POC (done)

- Multi-signal verify + scoring
- Bulk CSV + history + stats
- Services suite (finder, activity, DNS auth tools)
- Light/dark UI
- Local SQLite
- Free deploy docs (Netlify + Fly)

**Exit:** Demoable locally and via public URL.

### Phase 1 — Public beta (2–3 weeks)

| Workstream | Deliverable |
|------------|-------------|
| Hosting | FE on Netlify, API on Fly with volume or Turso |
| Persistence | Durable DB; backups enabled |
| Security | Lock CORS; keep rate limits; security headers |
| UX | Production disclaimer; loading/cold-start messaging |
| QA | E2E smoke against staging URL |
| Docs | This pack kept current |

**Exit:** Shareable URL; data survives restart; basic abuse controls.

### Phase 2 — Production MVP (3–6 weeks)

| Workstream | Deliverable |
|------------|-------------|
| Auth | User signup/login + API keys |
| DB | Postgres + Alembic |
| Jobs | Background worker for bulk |
| Storage | S3/R2 for CSV |
| Quotas | Per-key daily limits |
| Observability | Sentry + uptime check |
| Legal | Privacy + terms |

**Exit:** Multi-user safe; billable usage events recorded (even if free).

### Phase 3 — Growth (ongoing)

- Redis cache + distributed rate limits
- Webhooks
- Stripe billing
- Team orgs/roles
- Higher bulk limits
- Status page
- Regional deploy options

### Phase 4 — Scale

- Horizontal API + workers
- Read replicas
- Dedicated SMTP egress reputation
- WAF / bot management
- SLOs + on-call

---

## 3. Milestone checklist (near-term)

### M1 — Live URL
- [ ] GitHub remote
- [ ] Fly API healthy
- [ ] Netlify FE wired to API
- [ ] CORS secrets set
- [ ] Smoke: verify + bulk + history

### M2 — Durable data
- [ ] Volume or hosted SQL
- [ ] Backup story documented
- [ ] Restore tested once

### M3 — Auth’d API
- [ ] API keys issued
- [ ] UI login or key management page
- [ ] Unauthenticated write paths closed

### M4 — Operable
- [ ] Error tracking
- [ ] Uptime alert
- [ ] `debugging.md` runbooks validated on a real incident drill

---

## 4. Capacity plan (rough)

| Stage | Verifies / day | Architecture |
|-------|----------------|--------------|
| Beta | < 5k | Single API + SQLite/Postgres |
| MVP | < 100k | Postgres + worker + cache |
| Growth | 100k–2M | Multi-instance + Redis + object storage |
| Scale | 2M+ | Sharded workers, dedicated egress, CDN edge cache for FE only |

---

## 5. Decision log (fill as you go)

| Date | Decision | Rationale |
|------|----------|-----------|
| | Fly vs Render for API | |
| | SQLite volume vs Postgres day-one | |
| | Auth vendor vs custom | |
| | Free tier caps | |

---

## 6. Dependencies / blockers

- Outbound SMTP reachability on chosen host
- Domain + DNS for custom API/FE hostnames
- Budget for always-on instance when free cold starts hurt UX
- Privacy review before storing customer lists at volume

---

## 7. Weekly operating rhythm

1. Pick one Phase 1/2 milestone
2. Implement + test
3. Deploy staging → production
4. Update `feature.md` status column
5. Note incidents in `debugging.md`
