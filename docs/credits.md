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
| free | 250 | $0 | $0 | – | 250 on signup, then reset to 250 on the 1st of each month (no rollover); bulk files ≤ 1,000 rows |
| starter | 25,000 | $23.99 | $239.90 | $0.96 | Auto-refills every 30 days |
| growth | 150,000 | $84.99 | $849.90 | $0.57 | Most popular · auto-refill |
| business | 500,000 | $249 | $2,490 | $0.50 | Auto-refills every 30 days |
| scale | 2,250,000 | $899 | $8,990 | $0.40 | Auto-refills every 30 days |
| Enterprise | above 2.25M | Contact us | Contact us | – | Card only, not an assignable plan (`SALES_CONTACT_EMAIL`) |

The annual price is always 10 × the monthly price, paid once upfront (2 months free). Annual
plans still receive their credits month by month. Admins pick Monthly or Annual when assigning
a plan (`billing` on `POST /api/v1/admin/credits/assign-plan`); an annual assignment is recorded
in the ledger as e.g. "Plan assign: Starter (annual, $239.90 billed upfront)".

## Credit rules (every plan)

1. **Unknown results and duplicates are free.** A check that returns `unknown` is refunded
   automatically (single, batch, bulk and scoring; `CREDIT_REFUND_UNKNOWN`). Batch and bulk lists are
   de-duplicated (case-insensitive) before charging.
2. **Subscription credits roll over while the plan is active.** Refills add to the balance. The
   wallet tracks the subscription part (`credit_wallets.plan_balance`), which is spent first. When a
   paid plan is cancelled (moved to Free, `users.plan_cancelled_at`), those credits stay usable for
   `PLAN_CANCEL_GRACE_DAYS` (90) days, then the unused ones are removed with a `plan_expiry` ledger row.
   Assigning a paid plan again within the 90 days keeps them. Switching between paid plans is not a
   cancellation. Refunds return subscription credits to the subscription part, never more than
   were spent (`plan_refundable`).
3. **Pack credits never expire.** Packs, admin grants and credits from before migration 0009 are
   never removed.

`GET /api/v1/credits/me` returns `plan_credits` and `plan_credits_expire_at`.

**Free plan:** on the 1st of each month (UTC) the balance is topped back up to 250. Unused free
credits do not roll over; credits above 250 (packs, grants) are kept. Free bulk files are limited
to `FREE_BULK_MAX_ROWS` (1,000) rows. Credits can only be used after the email address is verified
(`REQUIRE_EMAIL_VERIFICATION`). Default prices live in
`PLAN_MONTHLY_PRICE_USD` (`backend/app/services/credits.py`); credits in `PLAN_*_CREDITS`
settings. An admin can change any paid plan's monthly price and any pack's price under
**Admin → Plans & pricing → Edit prices** (see below). Plan ids are stored on `users.plan`: never rename one, change only its values.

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

Default prices are in `PACKS` in `backend/app/services/credits.py`. Pack credits never expire
(a plan's monthly refill adds to the balance, it does not reset it).

| Pack id | Credits | Price (USD) | Per 1,000 checks |
|---------|---------|-------------|------------------|
| topup_1500 | 1,500 | $2.99 | $1.99 |
| topup_10000 | 10,000 | $12.99 | $1.30 |
| topup_75000 | 75,000 | $59.99 | $0.80 |
| topup_150000 | 150,000 | $99.99 | $0.67 |
| topup_500000 | 500,000 | $299.99 | $0.60 |
| topup_1000000 | 1,000,000 | $449.99 | $0.45 |

New users: **250** credits (`WELCOME_CREDITS`, the Free plan's first month) + plan `free`. Seed admin: **10_000**.

## APIs

- `GET /api/v1/credits/me` — balance, plan, plans catalog, packs, prices
- `GET /api/v1/credits/ledger`
- `POST /api/v1/admin/credits/grant`
- `POST /api/v1/admin/credits/grant-pack`
- `POST /api/v1/admin/credits/assign-plan`
- `POST /api/v1/credits/enterprise-inquiry` — Enterprise "Contact team" form (max 3 per user per day); emailed to `SALES_CONTACT_EMAIL`, or `SEED_ADMIN_EMAIL` when empty
- `GET /api/v1/admin/enterprise-inquiries` — the requests, newest first (also shown on Admin → Pricing)
- `GET /api/v1/credits/fx-rates` — public, live USD exchange rates (cached 6 h)

Prices are stored and billed in USD only. Other currencies are display conversions at the
live rate, shown with "≈". Prices always start in USD; a currency picked in the selector applies
for that visit only (a reload starts in USD again). The last live rates are cached in the browser.

## Revenue (Admin → Analytics)

All amounts are USD (the page converts them with the currency selector). Rates cover the last 30 days.

| Metric | How it is computed |
|--------|--------------------|
| MRR / ARR | Sum over paying customers of the monthly price (annual plans: annual price ÷ 12); ARR = MRR × 12 |
| Paying customers | Customers on a paid plan |
| Avg revenue / customer | MRR ÷ paying customers |
| Churn | Customers paying at the window start who cancelled or were deleted in it ÷ those customers |
| Free → paid | Customers on Free during the window who started a paid plan in it ÷ those customers |
| Unused prepaid | Credits held by customers on a paid plan, in a cancellation grace period, or who bought a pack |
| Cost / 1,000 checks | `MONTHLY_INFRA_COST_USD` ÷ checks performed × 1,000, next to the lowest price per 1,000 |

Plan history lives on `users`: `plan_billing` (monthly/annual), `paid_since` (start of the
current subscription) and `plan_cancelled_at`. They are set when an admin assigns a plan, so
churn and conversion count from migration 0010 on. Checks performed = credits used, minus
refunds for work that never ran (refunded unknown results still count: the check ran).

Env knobs: `WELCOME_CREDITS`, `MONTHLY_INFRA_COST_USD`, `FREE_BULK_MAX_ROWS`, `PLAN_CANCEL_GRACE_DAYS`, `SEED_ADMIN_CREDITS`, `PLAN_*_CREDITS`, `PLAN_PERIOD_DAYS`, `CREDIT_COST_*`, `CREDIT_REFUND_UNKNOWN`.

## Changing prices (admin)

**Admin → Plans & pricing → Edit prices** sets the USD price of each paid plan (monthly) and
each pack. The tables in this file are the built-in defaults.

- Saved prices go in the `price_overrides` table (migration `20261207_0011`). Only changed
  items have a row, so **Reset** (or entering the default) puts an item back on its default.
- The annual price is always 10 × the new monthly price; the cost per 1,000 checks is
  recalculated. The Free plan cannot be priced.
- Every API process re-reads prices at most every 30 seconds (`PRICE_CACHE_SECONDS`), so
  customers see a change on the Pricing page within 30 seconds.
- Plan assignment, billing labels and revenue analytics (MRR) use the current prices.
- API: `GET /api/v1/admin/pricing` lists each item with its current and default price;
  `PUT /api/v1/admin/pricing` with `{"prices": {"plan:starter": 29.99, "pack:topup_1500": null}}`
  changes them (`null` = default). Prices must be between $0.01 and $1,000,000; one bad value
  saves nothing.
