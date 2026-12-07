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

| Plan | Monthly credits | Monthly (USD) | Annual (USD) | Per 1,000 checks | Notes |
|------|-----------------|---------------|--------------|------------------|-------|
| free | 250 | $0 | $0 | – | Welcome credits on signup |
| starter | 25,000 | $23.99 | $239.90 | $0.96 | Auto-refills every 30 days |
| growth | 150,000 | $84.99 | $849.90 | $0.57 | Most popular · auto-refill |
| business | 500,000 | $249 | $2,490 | $0.50 | Auto-refills every 30 days |
| scale | 2,250,000 | $899 | $8,990 | $0.40 | Auto-refills every 30 days |
| Enterprise | above 2.25M | Contact us | Contact us | – | Card only, not an assignable plan (`SALES_CONTACT_EMAIL`) |

The annual price is always 10 × the monthly price. Prices live in
`PLAN_MONTHLY_PRICE_USD` (`backend/app/services/credits.py`); credits in `PLAN_*_CREDITS`
settings. Plan ids are stored on `users.plan`: never rename one, change only its values.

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

Defined in `PACKS` in `backend/app/services/credits.py`. Pack credits never expire
(a plan's monthly refill adds to the balance, it does not reset it).

| Pack id | Credits | Price (USD) | Per 1,000 checks |
|---------|---------|-------------|------------------|
| topup_1500 | 1,500 | $2.99 | $1.99 |
| topup_10000 | 10,000 | $12.99 | $1.30 |
| topup_75000 | 75,000 | $59.99 | $0.80 |
| topup_150000 | 150,000 | $99.99 | $0.67 |
| topup_500000 | 500,000 | $299.99 | $0.60 |
| topup_1000000 | 1,000,000 | $449.99 | $0.45 |

New users: **50** welcome credits + plan `free`. Seed admin: **10_000**.

## APIs

- `GET /api/v1/credits/me` — balance, plan, plans catalog, packs, prices
- `GET /api/v1/credits/ledger`
- `POST /api/v1/admin/credits/grant`
- `POST /api/v1/admin/credits/grant-pack`
- `POST /api/v1/admin/credits/assign-plan`
- `POST /api/v1/credits/enterprise-inquiry` — Enterprise "Contact team" form (max 3 per user per day); emailed to `SALES_CONTACT_EMAIL`, or `SEED_ADMIN_EMAIL` when empty
- `GET /api/v1/admin/enterprise-inquiries` — the requests, newest first (also shown on Admin → Pricing)

Env knobs: `WELCOME_CREDITS`, `SEED_ADMIN_CREDITS`, `PLAN_*_CREDITS`, `PLAN_PERIOD_DAYS`, `CREDIT_COST_*`, `CREDIT_REFUND_UNKNOWN`.
