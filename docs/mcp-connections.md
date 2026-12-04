# MCP Connections — Vali-Mail

MCP (Model Context Protocol) servers connect Cursor/agents to external systems without custom one-off scripts. Use them to speed delivery and ops for Vali-Mail.

---

## 1. Goals

- Let agents read docs, issues, logs, and design context safely
- Automate repetitive ops checks (health, PR status)
- Keep secrets out of prompts — MCP auth stays in Cursor’s secure config

---

## 2. Recommended MCP stack

| MCP server | Use for Vali-Mail | Priority |
|------------|-------------------|----------|
| **Filesystem / repo** (built-in) | Code edits, docs | Required |
| **GitHub** | PRs, issues, Actions | High |
| **Browser / fetch** | Smoke the public URL, read OpenAPI | High |
| **Sentry** | Error triage | High (after Sentry wired) |
| **Postgres / SQL** | Read-only staging queries | Medium |
| **Notion / Docs** | Product specs sync | Optional |
| **Slack** | Incident notifications | Optional |
| **Stripe** | Billing debugging | Future |
| **Linear/Jira** | Sprint tickets | Optional |
| **Cloudflare / Netlify** | Deploy status (if available) | Optional |

---

## 3. Suggested Cursor MCP config sketch

Store in Cursor MCP settings (illustrative — adjust to official server packages):

```json
{
  "mcpServers": {
    "github": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-github"],
      "env": { "GITHUB_PERSONAL_ACCESS_TOKEN": "${GITHUB_PAT}" }
    },
    "sentry": {
      "command": "npx",
      "args": ["-y", "mcp-server-sentry"],
      "env": { "SENTRY_AUTH_TOKEN": "${SENTRY_TOKEN}" }
    }
  }
}
```

Use environment variables / OS secret store — **never commit tokens**.

---

## 4. Connection matrix by workflow

| Workflow | MCPs | Agent |
|----------|------|-------|
| Implement feature from issue | GitHub + repo | Feature Agent |
| Review PR | GitHub | Security / QA Agent |
| Debug prod 500s | Sentry + repo | Support Debug Agent |
| Verify deploy | Fetch public `/health` + Netlify URL | Deploy Agent |
| Schema investigation | Postgres read-only (staging) | DB Migration Agent |
| Billing disputes | Stripe (future) | Integration Agent |

---

## 5. Safety rules for MCP

1. Prefer **read-only** credentials for production data
2. Staging DB MCP ≠ production DB MCP
3. Block tools that can `DROP` / mass-delete unless explicitly enabled for a session
4. Do not paste MCP tokens into chat
5. Log which MCP was used in PR descriptions when it influenced a change

---

## 6. Vali-Mail-specific MCP use cases

### 6.1 OpenAPI sync
Agent fetches `https://<api>/openapi.json` and diffs against `docs/api.md`.

### 6.2 Post-deploy smoke
Agent hits `/health` and runs a verify of `not-an-email` expecting `invalid`.

### 6.3 Error class clustering
Sentry MCP groups “SMTP timeout” vs “DB locked” for prioritization.

### 6.4 Docs maintenance
When routers change, agent updates `api.md` + `feature.md` in the same PR.

---

## 7. Rollout plan

1. Enable GitHub MCP
2. Add public URL fetch smoke to Deploy Agent checklist
3. Wire Sentry + Sentry MCP after Phase 2
4. Add staging Postgres read-only MCP
5. Evaluate Stripe/Slack MCPs when those integrations exist

---

## 8. Checklist

- [ ] MCP servers listed in team onboarding
- [ ] Tokens rotated quarterly
- [ ] Prod write tools disabled by default
- [ ] `agents.md` references this file for tool mapping
