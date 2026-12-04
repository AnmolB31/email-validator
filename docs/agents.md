# Agents — Vali-Mail

This document defines **AI coding / ops agents** that help build, operate, and extend Vali-Mail safely. Agents are assistants with scoped tools — not autonomous production mutators without human approval.

---

## 1. Principles

1. **Least privilege** — each agent only gets tools it needs
2. **No secret exfiltration** — never print API keys, DB URLs with passwords, or `.env` contents into chats/logs
3. **Human gate for prod** — deploys, schema drops, and auth changes require explicit user confirmation
4. **Honest validation** — agents must not “improve” accuracy by fabricating SMTP accepts
5. **Docs-first** — prefer updating `docs/*` when changing contracts

---

## 2. Agent roster

| Agent | Mission | Primary tools |
|-------|---------|---------------|
| **Feature Agent** | Implement UI/API features per PRD | repo edit, tests, linter |
| **API Contract Agent** | Keep OpenAPI / `api.md` aligned | read routers/schemas, update docs |
| **DB Migration Agent** | Design Alembic migrations | models, migration files, dry-run |
| **Deploy Agent** | Guide Netlify/Fly/Render cutovers | DEPLOY.md, secrets checklist (no secret values) |
| **QA / E2E Agent** | Write and run test plans | pytest, Playwright, curl smoke |
| **Security Agent** | Threat review, dependency audit | code review, `authentication-and-security.md` |
| **Observability Agent** | Logging/tracing/Sentry wiring | middleware, config |
| **Support Debug Agent** | Diagnose prod incidents | logs patterns from `debugging.md` (read-only prod) |
| **Integration Agent** | Webhooks, Stripe, ESP connectors | `integrations.md` |
| **MCP Ops Agent** | Wire MCP servers for Cursor workflows | `mcp-connections.md` |

---

## 3. Recommended Cursor agent behaviors

### Feature Agent prompt sketch

```text
Implement only the scoped feature. Follow existing FastAPI/React patterns.
Update docs/feature.md and api.md if the contract changes.
Add/adjust pytest coverage. Do not commit secrets. Do not weaken SMTP honesty.
```

### Security Agent prompt sketch

```text
Review auth, CORS, rate limits, PII handling, and dependency risk.
Propose fixes; do not disable security controls for convenience.
```

### Deploy Agent prompt sketch

```text
Produce exact host settings for FE/BE/DB.
Never ask to paste live secrets into chat; use secret store names only.
```

---

## 4. Tooling boundaries

| Allowed | Disallowed |
|---------|------------|
| Edit app code + docs | Force-push main |
| Run local tests | Production DB deletes without backup proof |
| Read OpenAPI | Commit `.env`, key files |
| Suggest infra commands | Bypass rate limits “for demo” in prod |
| Use MCP: docs, GitHub, Sentry (read) | Unscoped shell on prod SSH by default |

---

## 5. Agent ↔ MCP mapping

See `mcp-connections.md` for server list. Typical bindings:

- Feature / API agents → repo + browser preview
- Deploy agent → host dashboards (manual) + GitHub
- Support agent → Sentry/Logs MCP (read)
- Integration agent → Stripe/GitHub MCP when enabled

---

## 6. Guardrails checklist (every agent run)

- [ ] Scope stated (files / endpoints)
- [ ] Tests identified
- [ ] PII / secrets handling confirmed
- [ ] Docs updated if user-facing or contract change
- [ ] Rollback note for risky infra changes

---

## 7. Future productized agents (inside Vali-Mail)

Optional in-product assistants (not Cursor):

1. **List hygiene agent** — suggests segments to remove (risky/unknown) before send
2. **DNS fix agent** — explains SPF/DKIM/DMARC failures in plain language
3. **Quota coach** — recommends plan when nearing limits

These must call the same APIs humans use and never hide uncertainty.
