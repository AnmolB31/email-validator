# Vali-Mail — Production Documentation Pack

This folder is the **single source of truth** for turning the Vali-Mail POC into a scalable, internet-hosted, production web application.

Use these docs when planning features, hiring, onboarding, deploying, securing, integrating MCP/agents, and operating the live product.

---

## Document map

| File | Purpose |
|------|---------|
| [../backend/README.md](../backend/README.md) | **Backend reference, written from the current code**: config, auth, data model, every endpoint, validation pipeline, scoring, bulk engine, credits, deployment, known issues |
| [../frontend/README.md](../frontend/README.md) | **Frontend reference, written from the current code**: routing and guards, API layer, contexts, every page and component, theming, build/deploy, recipes |
| [PRD.md](./PRD.md) | Product requirements, personas, success metrics |
| [plan.md](./plan.md) | Roadmap from POC → MVP → scale |
| [feature.md](./feature.md) | Feature inventory (current + planned) |
| [design.md](./design.md) | UX, UI system, brand, accessibility |
| [architecture.md](./architecture.md) | System design, hosting, scaling topology |
| [database.md](./database.md) | Schema, migrations, persistence strategy |
| [api.md](./api.md) | REST contract, versioning, errors |
| [email-validation.md](./email-validation.md) | How an address is judged valid, risky, invalid or unknown: every check, outside call, score rule and setting |
| [authentication-and-security.md](./authentication-and-security.md) | Auth, secrets, abuse, compliance |
| [project-implementation.md](./project-implementation.md) | How the codebase is structured and built |
| [setup.md](./setup.md) | Local + production setup |
| [integrations.md](./integrations.md) | Third-party services and webhooks |
| [mcp-connections.md](./mcp-connections.md) | MCP servers for AI/ops workflows |
| [agents.md](./agents.md) | AI agents roles, tools, guardrails |
| [testing.md](./testing.md) | Unit, API, E2E, load, production checks |
| [debugging.md](./debugging.md) | Runbooks, logs, common failures |

Related root docs:

- `../README.md` — quick local demo
- `../DEPLOY.md` — free public deploy (Netlify + Fly.io)

---

## Current product snapshot

| Layer | Stack | Host (recommended free → paid) |
|-------|--------|--------------------------------|
| Frontend | React + Vite + TypeScript + Tailwind | Netlify / Cloudflare Pages / Vercel |
| Backend | FastAPI + Uvicorn | Fly.io / Render / Railway / Cloud Run |
| Database | **PostgreSQL** (Alembic) | Docker local → Neon / RDS / Fly Postgres |
| Cache / jobs | (planned) Redis + workers | Upstash / Redis Cloud |
| Auth | (planned) API keys + OAuth | Clerk / Auth0 / custom JWT |

---

## How to use this pack

1. Read **PRD** + **plan** to align scope.
2. Follow **setup** for local and cloud.
3. Implement using **architecture**, **database**, **api**, **features**.
4. Harden with **authentication-and-security**.
5. Wire **integrations**, **mcp-connections**, **agents**.
6. Prove quality with **testing**; operate with **debugging**.

---

## Production definition of done

A release is “live and production-ready” when:

- [ ] Public HTTPS frontend URL works on mobile + desktop
- [ ] API health green; CORS locked to frontend origins
- [ ] Persistent database (not ephemeral disk)
- [ ] Auth + rate limits + audit logging enabled
- [ ] E2E smoke suite green against staging
- [ ] Error tracking + uptime monitoring connected
- [ ] Secrets only in host secret store (never in git)
- [ ] Rollback path documented and tested once
