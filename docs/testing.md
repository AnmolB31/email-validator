# Testing (Including End-to-End) — Vali-Mail

## 1. Test pyramid

```text
        E2E (UI ↔ API ↔ DB)
           /        \
     API/integration   Contract/OpenAPI
           \        /
          Unit (scoring, parsers, policies)
```

---

## 2. What exists today

Backend pytest suite under `backend/tests/`:

| Area | Files (examples) |
|------|------------------|
| Syntax | `test_syntax.py` |
| Role / disposable | `test_role_disposable.py` |
| Scoring | `test_scoring.py` |
| Provider SMTP policy | `test_provider_smtp_policy.py` |
| Validator mocked | `test_validator_mocked.py` |
| Enrichment | `test_enrichment.py` |
| Deliverability helpers | `test_deliverability.py` |
| Bulk CSV | `test_bulk_csv.py` |

Run:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
python -m pytest -q
```

Tests **must not** require live SMTP. Use mocks/fakes for network.

---

## 3. Unit testing standards

- Pure functions: table-driven cases
- Scoring: assert boundaries and reason strings for major branches
- Provider policy: major domains never hard-invalid solely on greylist-like SMTP
- CSV: empty, duplicates, oversized, missing column

---

## 4. API testing

### Automated (pytest + httpx / TestClient)

Cover:

- `POST /api/v1/verify` invalid → 200 with status invalid (or 422 for empty)
- Rate limit → 429 + `Retry-After` ≥ 1
- Bulk upload happy path + reject oversize
- Services domain validation 400s
- `/health` shape

### Manual curl smoke

```powershell
curl http://localhost:8000/health
curl -X POST http://localhost:8000/api/v1/verify -H "Content-Type: application/json" -d "{\"email\":\"not-an-email\"}"
```

---

## 5. End-to-end (E2E)

### 5.1 Scope

Browser flows against a running stack (local or staging):

1. Open Dashboard — stats load or empty state
2. Verify `not-an-email` → Invalid UI
3. Verify a well-formed public domain address → checks render (status may vary)
4. Bulk upload `samples/demo_emails.csv` → progress → download
5. History shows new rows
6. Services: DMARC/server-test for a known domain
7. Theme toggle persists after refresh

### 5.2 Tooling recommendation

| Tool | Role |
|------|------|
| Playwright | Primary E2E |
| Cypress | Alternative |
| Checkly / Playwright in CI | Staging synthetic monitors |

Suggested folder: `frontend/e2e/` (to add).

### 5.3 Playwright sketch

```ts
test("invalid email shows invalid status", async ({ page }) => {
  await page.goto("/verify");
  await page.getByLabel(/email/i).fill("not-an-email");
  await page.getByRole("button", { name: /verify/i }).click();
  await expect(page.getByText(/invalid/i)).toBeVisible();
});
```

Use `E2E_BASE_URL` pointing at Netlify staging.

### 5.4 E2E data policy

- Prefer disposable test emails / synthetic domains
- Never use real customer lists
- Isolate staging DB

---

## 6. Load & resilience

| Test | Goal |
|------|------|
| k6/Locust verify RPS | Find rate-limit and DB saturation |
| Bulk 1k rows | Duration + memory |
| Cold start | First-byte after idle on free host |
| SMTP blocked simulation | App returns Unknown, no crash |

---

## 7. Production acceptance (go-live)

- [ ] Unit/API suite green in CI
- [ ] E2E smoke on staging green
- [ ] `/health` monitored
- [ ] CORS verified from real FE origin
- [ ] Backup restore drill noted
- [ ] Error tracking receives a test event

---

## 8. CI pipeline (target)

```text
lint → pytest → frontend build → (optional) Playwright against preview URL
```

Block merge on failing unit/API tests. E2E can be nightly + pre-release.

---

## 9. Flakiness rules

- No live SMTP in CI
- Mock time/network
- Retry only network-bound E2E steps once; fix root cause if recurring
- Record request_id on failures for debugging
