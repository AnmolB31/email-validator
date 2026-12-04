# Credits — Vali-Mail

Per-user prepaid credit wallets with **named plans**, **PAYG packs**, **hard stop** at zero, and **fair billing** for inconclusive results.

## Rules

- Each account has its own `credit_wallets` row (never shared).
- Paid actions debit credits **before** work runs.
- If `balance < cost` → HTTP **402** and the action does not run.
- **Unknown** verify / bulk rows are refunded after the result (fair billing).
- Bulk duplicates are never charged (unique emails only).
- Admin assigns plans, grants packs, or tops up custom amounts.
- Admins are **providers** — they cannot call product verify/bulk/services APIs.
- Each end user has per-service grants (`users.service_grants`); disabled services return HTTP 403.

## Named plans (defaults)

| Plan | Monthly credits | Display price | Notes |
|------|-----------------|---------------|-------|
| free | 100 | $0 | Welcome credits on signup |
| starter | 2,000 | $49/mo | Auto-refills every 30 days |
| growth | 10,000 | $149/mo | Most popular · auto-refill |
| business | 25,000 | $349/mo | Auto-refills every 30 days |

UI: user `/pricing`, wallet `/credits`, admin `/admin/plans`.

Admin `POST /api/v1/admin/credits/assign-plan` sets `users.plan` + `plan_period_start` and optionally grants the allotment immediately. Starter+ plans refill on period rollover when the user next uses credits.

## Prices (defaults)

| Service | Credits |
|---------|---------|
| verify | 1 |
| bulk (per unique email) | 1 |
| finder | 2 |
| activity / server-test / dmarc / blacklist | 1 each |

## Packs (PAYG top-ups)

| Pack id | Credits |
|---------|---------|
| topup_100 | 100 |
| topup_500 | 500 |
| topup_2000 | 2,000 |
| topup_10000 | 10,000 |

New users: **50** welcome credits + plan `free`. Seed admin: **10_000**.

## APIs

- `GET /api/v1/credits/me` — balance, plan, plans catalog, packs, prices
- `GET /api/v1/credits/ledger`
- `POST /api/v1/admin/credits/grant`
- `POST /api/v1/admin/credits/grant-pack`
- `POST /api/v1/admin/credits/assign-plan`

Env knobs: `WELCOME_CREDITS`, `SEED_ADMIN_CREDITS`, `PLAN_*_CREDITS`, `PLAN_PERIOD_DAYS`, `CREDIT_PACK_*`, `CREDIT_COST_*`, `CREDIT_REFUND_UNKNOWN`.
