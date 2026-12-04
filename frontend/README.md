# Vali-Mail Frontend

React single-page app for Vali-Mail. It has two separate areas:

- **Customer workspace** (`/`): verify emails, run bulk list cleaning, view history and stats, use the deliverability tools, manage API keys and allow/block lists, and see credits and pricing.
- **Provider (admin) console** (`/admin`): monitoring, user management, plans and credits, analytics, user lookup.

The backend is documented in [`../backend/README.md`](../backend/README.md). This document covers only the UI.

---

## Contents

1. [Tech stack](#1-tech-stack)
2. [Directory layout](#2-directory-layout)
3. [Running locally](#3-running-locally)
4. [Configuration](#4-configuration)
5. [App bootstrap and provider tree](#5-app-bootstrap-and-provider-tree)
6. [Routing and access control](#6-routing-and-access-control)
7. [API layer](#7-api-layer)
8. [Global state (contexts)](#8-global-state-contexts)
9. [Pages](#9-pages)
10. [Components](#10-components)
11. [Styling and theming](#11-styling-and-theming)
12. [Types](#12-types)
13. [Build and deployment](#13-build-and-deployment)
14. [How-to recipes](#14-how-to-recipes)
15. [Known issues and caveats](#15-known-issues-and-caveats)

---

## 1. Tech stack

| Concern | Choice |
|---|---|
| Framework | React 18 + TypeScript 5.6 |
| Build / dev server | Vite 5 |
| Routing | react-router-dom 6 (nested routes, `<Outlet/>` guards) |
| Styling | Tailwind CSS 3 + CSS custom properties (light/dark) |
| Charts | Recharts 2 (Dashboard, Admin Analytics, Deliverability) |
| HTTP | Native `fetch` behind a thin wrapper (`src/api/http.ts`) |
| State | React Context only (no Redux / React Query) |

There are no component or UI libraries: every component is hand-built in `src/components/`.

---

## 2. Directory layout

```
frontend/
├── index.html
├── vite.config.ts          # dev server 127.0.0.1:5173, vendor chunk splitting
├── tailwind.config.js      # maps Tailwind colors to CSS variables
├── postcss.config.js
├── tsconfig.json / tsconfig.node.json
├── Dockerfile              # node build → Caddy static server + /api reverse proxy
├── Caddyfile               # HTTPS, SPA fallback, /api proxy, cache headers
├── netlify.toml            # Netlify build + SPA redirect
├── .env.example            # VITE_API_BASE_URL
├── public/                 # logo.svg, favicon.svg
└── src/
    ├── main.tsx            # provider tree + BrowserRouter
    ├── App.tsx             # all routes (lazy-loaded pages)
    ├── index.css           # Tailwind layers, theme variables, shared classes
    ├── api/
    │   ├── http.ts         # apiRequest / apiDownload, token storage, error handling
    │   ├── client.ts       # verify, stats, history, bulk
    │   ├── auth.ts         # auth + all admin endpoints
    │   ├── credits.ts      # wallet, ledger, admin grants/plans
    │   ├── services.ts     # scoring, finder, activity, server-test, dmarc, blacklist
    │   └── account.ts      # API keys, allow/block rules
    ├── auth/
    │   ├── AuthContext.tsx     # current user, login/register/logout
    │   ├── ProtectedRoute.tsx  # login + role gate
    │   └── ServiceRoute.tsx    # per-service grant gate
    ├── credits/CreditsContext.tsx   # balance, plan, prices, service grants
    ├── currency/                    # display-currency conversion (prices stored in USD)
    │   ├── currencies.ts
    │   └── CurrencyContext.tsx
    ├── theme/ThemeProvider.tsx      # light/dark
    ├── data/servicesCatalog.ts      # services menu: columns, routes, icons
    ├── layouts/
    │   ├── AppLayout.tsx            # customer header/nav/footer
    │   └── AdminLayout.tsx          # admin header/nav
    ├── components/                  # shared UI
    ├── pages/                       # customer pages
    │   ├── services/                # one page per deliverability tool
    │   └── admin/                   # admin console pages
    └── types/index.ts               # verification / bulk / history / stats types
```

---

## 3. Running locally

```bash
cd frontend
npm install
cp .env.example .env        # optional: defaults to http://localhost:8000
npm run dev                 # http://127.0.0.1:5173
```

The backend must be running (see the backend README) and must allow `http://localhost:5173` / `http://127.0.0.1:5173` in CORS. It does by default outside production.

| Script | What it does |
|---|---|
| `npm run dev` | Vite dev server with HMR on `127.0.0.1:5173` |
| `npm run build` | `tsc -b` (type-check) then `vite build` → `dist/` |
| `npm run preview` | Serve the built `dist/` locally |

There are no lint or test scripts yet. `npm run build` is the type-check gate.

**Logging in:** the seed admin (`admin@example.com` / `Admin@12345` by default) only sees the admin console. Register a normal account on `/register` to use the customer workspace.

---

## 4. Configuration

| Variable | Default | Meaning |
|---|---|---|
| `VITE_API_BASE_URL` | `http://localhost:8000` (when **unset**) | Backend origin. Set it to an **empty string** for same-origin deployments, where Caddy/Nginx proxies `/api` (the Docker image does this) |

`VITE_*` variables are inlined at **build time**, so changing them requires a rebuild.

Browser storage keys:

| Key | Contents |
|---|---|
| `vali_mail_token` | JWT access token |
| `vali-mail-theme` | `light` \| `dark` |
| `vali-mail-currency` | Display currency code (default `INR`) |
| `valimail.bulk.activeJob` | ID of the bulk job being tracked, so polling resumes after a reload |

---

## 5. App bootstrap and provider tree

`src/main.tsx`:

```
<StrictMode>
  <ThemeProvider>            ← sets data-theme on <html>
    <BrowserRouter>
      <AuthProvider>         ← loads /auth/me if a token exists
        <CurrencyProvider>   ← display currency
          <CreditsProvider>  ← loads /credits/me when a user is present
            <App/>           ← routes
```

The order matters. `CreditsProvider` reads `useAuth()`, so it must sit inside `AuthProvider`. Route guards use both contexts.

---

## 6. Routing and access control

All routes are defined in `src/App.tsx`. Except for the dashboard, login/register, services index and verify pages, every page is **lazy-loaded** with `React.lazy`, inside a single `<Suspense>` fallback.

### Guards

| Guard | File | Behavior |
|---|---|---|
| `ProtectedRoute` | `auth/ProtectedRoute.tsx` | Shows a spinner while the session loads. No user → `/login` (saves `from`). **An admin on a customer route → `/admin`**. A non-admin on an admin route → `/` |
| `ProtectedRoute adminOnly` | same | Admin console gate |
| `ServiceRoute service="…"` | `auth/ServiceRoute.tsx` | Waits for credits/grants to load. If the user lacks that grant → `/services` with `state.denied` |

These guards are for UX only. The backend enforces the same rules (`require_end_user`, `require_service`, `require_admin`).

### Route map

**Public**

| Path | Page |
|---|---|
| `/login` | `Login` |
| `/register` | `Register` |

**Customer workspace**: `ProtectedRoute` → `AppLayout`

| Path | Page | Service grant |
|---|---|---|
| `/` | `Dashboard` | — |
| `/services` | `Services` (catalog of granted tools) | — |
| `/history` | `History` | — |
| `/pricing` | `PricingPage` | — |
| `/credits` | `CreditsPage` | — |
| `/api-docs` | `ApiDocs` | — |
| `/settings` | `SettingsPage` (API keys & allow/block lists) | — |
| `/verify` | `Verify` | `verify` |
| `/bulk` | `BulkVerify` | `bulk` |
| `/services/scoring` | `EmailScoring` | `scoring` |
| `/services/finder` | `EmailFinder` | `finder` |
| `/services/activity` | `EmailActivity` | `activity` |
| `/services/warmup` | `EmailWarmup` | `warmup` |
| `/services/placement` | `InboxPlacement` | `placement` |
| `/services/server-test` | `ServerTesting` | `server_test` |
| `/services/blacklist` | `BlacklistMonitor` | `blacklist` |
| `/services/dmarc` | `DmarcMonitor` | `dmarc` |
| `/services/deliverability` | `DeliverabilityDashboard` | `deliverability` |

**Admin console**: `ProtectedRoute adminOnly` → `AdminLayout`

| Path | Page |
|---|---|
| `/admin` | `AdminMonitoringPage` (overview + sessions) |
| `/admin/users` | `AdminUsers` |
| `/admin/plans` | `AdminPlansPage` |
| `/admin/analytics` | `AdminAnalyticsPage` |
| `/admin/queries` | `AdminQueriesPage` |
| `/admin/credits` → `/admin/plans`, `/admin/sessions` and `/admin/system` → `/admin` | legacy redirects |

Any unknown path → `/`.

> `pages/admin/AdminCredits.tsx`, `AdminOverview.tsx`, `AdminSessions.tsx` and `AdminSystem.tsx` are no longer routed. Their features were merged into Monitoring and Plans. They are candidates for deletion.

---

## 7. API layer

### `src/api/http.ts`: the only place that calls `fetch`

- **Base URL:** `VITE_API_BASE_URL` (trailing slashes removed). If unset → `http://localhost:8000`. If an empty string → same origin.
- **`apiRequest<T>(path, options)`**
  - Adds `Authorization: Bearer <token>` when a token is stored.
  - Sets `Content-Type: application/json` when there is a non-`FormData` body.
  - Network failure → `ApiError("Cannot reach the API at …", 0)`.
  - Non-2xx → reads `detail` from the JSON body (joins arrays of validation messages) and throws `ApiError(message, status)`.
  - **401** → clears the token and redirects to `/login`, except when already on `/login` or `/register`.
  - **402** → throws an `ApiError` with an "out of credits" message, so pages can show a top-up prompt.
  - **204** → returns `undefined`.
- **`apiDownload(path, filename)`**: an authenticated download. It fetches with the bearer header, turns the response into a Blob, clicks a temporary `<a download>`, and revokes the object URL after 10 s. Bare links can't be used, because they can't send the auth header.
- **`ApiError`**: `Error` plus `status: number`. Pages check `err.status` (for example `402`).

### Endpoint modules

| Module | Functions → backend endpoint |
|---|---|
| `client.ts` | `verifyEmail` → `POST /verify` · `getStats` → `GET /stats` · `getHistory` → `GET /history` · `createBulkJob` (FormData: `file`, `callback_url`) → `POST /bulk` · `getBulkJob`, `listBulkJobs`, `cancelBulkJob`, `deleteBulkJob`, `getBulkPreview`, `downloadBulkResults({format, status})` · `checkHealth` → `GET /health` |
| `auth.ts` | `login`, `register` (store the token) · `fetchMe` · `logoutServer` · Admin: `fetchAdminOverview`, `fetchAdminSessions`, `revokeAdminSession`, `listUsers`, `createUser`, `updateUser`, `deleteUser`, `listDeletedUsers`, `fetchUserServices`, `updateUserServices`, `fetchAdminAnalytics`, `adminQueryUser` |
| `credits.ts` | `fetchCreditsMe` → `GET /credits/me` · `fetchCreditLedger` · Admin: `adminGrantCredits`, `adminGrantPack`, `adminAssignPlan` |
| `services.ts` | `verifyForScoring` → `/services/scoring` · `runEmailFinder` · `runActivityEstimate` · `runServerTest` · `runDmarcCheck` · `runBlacklistCheck` · `fetchDeliverabilityStats` → `GET /stats` |
| `account.ts` | `listApiKeys`, `createApiKey`, `revokeApiKey` · `listRules`, `addRule`, `deleteRule` |

Response types for these live next to the functions (`auth.ts`, `credits.ts`, `services.ts`, `account.ts`) or in `src/types/index.ts`.

---

## 8. Global state (contexts)

### `AuthContext` (`auth/AuthContext.tsx`)

| Value | Description |
|---|---|
| `user` | `AuthUser \| null` (id, email, username, full_name, role, plan, service_grants…) |
| `loading` | `true` until the first `/auth/me` resolves (or there is no token) |
| `isAdmin` | `user.role === "admin"` |
| `login(email, password)` / `register(email, username, password, fullName)` | Call the API, store the token, set `user` |
| `logout()` | `POST /auth/logout` (best effort), then clear the token and `user` |
| `refresh()` | Re-fetch `/auth/me`. On failure, clears the token |

### `CreditsContext` (`credits/CreditsContext.tsx`)

Loads `GET /credits/me` whenever `user` changes, and **again whenever the window regains focus**, so service grants or credits an admin changes in another tab show up.

| Value | Description |
|---|---|
| `balance`, `plan`, `plans`, `packs`, `prices` | Wallet and catalog data |
| `serviceGrants`, `serviceCatalog` | Which services the user can use |
| `hasService(id)` | Used by `ServiceRoute`, nav filtering and the Services page |
| `outOfCredits` | `balance <= 0` |
| `refundUnknown` | Whether unknown results are refunded (shown in the UI) |
| `loading` | Stays `true` until the first fetch for the current user finishes. This stops a hard refresh on `/bulk` from redirecting before grants arrive |
| `refresh()` | Call after any action that spends credits, to update the header balance |

### `CurrencyContext` (`currency/`)

The catalog stores all prices in **USD**. The UI converts them with fixed POC rates in `currencies.ts` (INR default, plus USD, EUR, GBP, AED, AUD, CAD, SGD, JPY). It exposes `currency`, `setCurrency`, `formatFromUsd(amount)` and `convertFromUsd(amount)`. These rates are for display only.

### `ThemeProvider` (`theme/ThemeProvider.tsx`)

`theme` (`light` | `dark`, default light), `toggleTheme`, `setTheme`. It writes `data-theme` to `<html>` and saves the choice to localStorage.

---

## 9. Pages

### Auth

| Page | Notes |
|---|---|
| `Login` | Email + password in an `AuthShell`. After login, admins go to `/admin` and users to `from` or `/` |
| `Register` | Email, username (3–30 chars, starts with a letter, `. _ -` allowed), full name, password. Mirrors the backend rules. Server errors are shown inline |

### Customer workspace

| Page | Backend calls | What it shows / does |
|---|---|---|
| **Dashboard** (`/`) | `GET /stats` | Greeting, quick "verify one email" input, link to bulk, KPI tiles (total, valid/invalid/risky/unknown %), list-health score, Recharts activity chart, recent verifications table. Empty state if there's no data yet |
| **Verify** (`/verify`) | `POST /verify` | Single-address form. The result shows a status badge, `ScoreMeter`, confidence, send recommendation, did-you-mean suggestion, a check card for each signal (syntax, domain, MX hosts, disposable, role, SMTP, catch-all), the **verification gates** list, score reasons, and enrichment (account, domain, domain age, provider, MX record, estimated first/last name, free email). Refreshes credits afterwards |
| **BulkVerify** (`/bulk`) | `POST /bulk`, `GET /bulk/{id}` (poll), `GET /bulk`, `/preview`, `/download`, `/cancel`, `DELETE` | Drag-and-drop or picker for `.csv/.txt/.xlsx`, optional callback URL. After upload it **polls every 2 s** (`POLL_MS`) and stops after 5 failures in a row. It shows phase, progress, rows/s, ETA and live counts. The active job ID is saved in localStorage so polling resumes after a reload. When done: preview tabs per status (paged 50, then +100 with "load more") and downloads (full CSV, per-status CSV, XLSX, ZIP). Cancel and delete actions. A recent jobs list |
| **History** (`/history`) | `GET /history` | Paginated table with a status filter and **exact-email** search (emails are encrypted server-side, so partial matches don't work) |
| **Services** (`/services`) | — | Catalog grouped into columns from `data/servicesCatalog.ts`. Only granted services are shown. Tools marked `preview` get a "Preview" badge. Shows a notice when redirected here by `ServiceRoute` (`state.denied`) |
| **Pricing** (`/pricing`) | from `CreditsContext` | `PricingPlans` cards (plans + packs) in the chosen currency. Purchases are handled by an admin (there is no payment gateway) |
| **Credits** (`/credits`) | `GET /credits/ledger` | Balance and plan KPIs, plus a paginated ledger of every debit, refund, grant and refill |
| **Settings** (`/settings`) | `/account/api-keys`, `/account/rules` | Create, list and revoke API keys. The full key is shown **once** after creation. Add or remove allow/block rules (an email or a whole domain) |
| **ApiDocs** (`/api-docs`) | `getApiBase()` | Developer page: base URL, auth (`X-API-Key`), endpoint list, a curl quick start, and a link to Swagger `/docs` |

### Service tools (`pages/services/`, all wrapped in `ServiceShell`)

| Page | Data source | Notes |
|---|---|---|
| `EmailScoring` | `POST /services/scoring` | Score-focused view of a verification |
| `EmailFinder` | `POST /services/finder` | First + last name + domain → ranked candidate addresses with validation status |
| `EmailActivity` | `POST /services/activity` | Engagement / activity score, band, telemetry, recommendation |
| `ServerTesting` | `POST /services/server-test` | SPF, DKIM, DMARC, MX, A results for a domain |
| `DmarcMonitor` | `POST /services/dmarc` | Parsed DMARC policy |
| `BlacklistMonitor` | `POST /services/blacklist` | DNSBL listings for an IP or domain (clean / listed / unknown counts) |
| `DeliverabilityDashboard` | `GET /stats` + `POST /services/server-test` | Pie chart of list-quality mix, plus a "domain auth pulse" (SPF/DKIM/DMARC) |
| `EmailWarmup` | **Client-only simulation** | A fixed 30-day ramp plan with an estimated reputation curve. No backend call (`preview`) |
| `InboxPlacement` | **Client-only simulation** | Heuristic placement estimate across Gmail, Outlook, Yahoo and Apple from the subject and sending domain. No backend call (`preview`) |

### Admin console (`pages/admin/`, `pages/AdminUsers.tsx`)

| Page | Backend calls | What it does |
|---|---|---|
| **Monitoring** (`/admin`) | `/admin/overview`, `/admin/sessions`, `POST /admin/sessions/{id}/revoke` | Platform KPIs (users, active sessions, verifications, jobs, DB, version) and the session table with revoke |
| **Users** (`/admin/users`) | `/admin/users` (list/create) | User table and a create-user modal. Each row opens **`AdminUserManageModal`**, which has four tabs: **Access** (username, name, role, active, password reset), **Plan** (assign plan, grant pack, grant custom credits), **Services** (toggle each grant), **Danger** (archive and delete with a reason) |
| **Plans / Pricing** (`/admin/plans`) | `GET /credits/me` | Read-only view of the plan and pack catalog (`PricingPlans`) |
| **Analytics** (`/admin/analytics`) | `/admin/analytics` | KPIs (users ever, live customers, active 7d, verifications, bulk jobs, utilization, paid mix), status distribution, 14-day Recharts series, top services, recent deletions, generated insights |
| **Queries** (`/admin/queries`) | `/admin/queries/user?q=` | Look up a user by id, email or username → profile, balance, grants, counts, recent ledger |

---

## 10. Components

All in `src/components/`. Every one is a named export.

| Component | Purpose |
|---|---|
| `AuthShell` | Two-column layout for the login/register pages |
| `PageHeader` | Eyebrow, title, description and an actions slot at the top of each page |
| `ServiceShell` | Shared frame for service-tool pages (title, description, `preview` badge) |
| `KpiTile` / `KpiGrid` | Metric tiles and their responsive grid |
| `StatusBadge` | Colored pill for `valid` / `invalid` / `risky` / `unknown` |
| `ScoreMeter` | 0–100 score bar or gauge |
| `EmptyState` | Placeholder with a title, description and optional action |
| `LoadingSpinner` | Spinner with an optional label |
| `Modal` / `ConfirmDialog` | Accessible dialog and a yes/no confirm built on it |
| `AdminUserManageModal` | Admin's per-user management modal (see Users above) |
| `PricingPlans` | Plan and pack cards, shared by Pricing and Admin Plans |
| `CurrencySelect` | Display-currency dropdown |
| `ThemeToggle` | Light/dark switch |
| `UserMenu` | Header avatar menu (settings, credits, logout) |
| `Logo`, `ServiceIcon` | Brand mark and icon set for the services catalog |

### Layouts

- **`AppLayout`**: sticky header with logo and nav (Overview, Verify, Bulk, History, Services, Pricing, API). **Nav items for services the user hasn't been granted are hidden.** It also has a credit balance chip linking to `/credits`, a theme toggle, the user menu and a footer.
- **`AdminLayout`**: admin header with nav (Monitoring, Users, Pricing, Analytics, Queries), a responsive mobile menu and the user menu.

---

## 11. Styling and theming

- **Design tokens** are CSS variables in `src/index.css` under `:root` / `html[data-theme="light"]` and `html[data-theme="dark"]`: `--bg`, `--bg-elevated`, `--bg-soft`, `--ink`, `--ink-soft`, `--ink-mute`, `--line`, `--accent` (orange `#c2410c` in light), `--ok`, `--bad`, `--warn`, `--info` (each with a `-soft` variant), plus radius and shadow tokens.
- **Tailwind** (`tailwind.config.js`) maps utility colors to those variables (`text-ink`, `bg-surface-elevated`, `border-line`, `text-accent`, `bg-ok-soft`…). The theme switches by changing `data-theme` alone, with no `dark:` variants needed. Dark mode is set to `["class", '[data-theme="dark"]']`.
- Font is Inter with system fallbacks. The max content width is `max-w-shell` (1440 px).
- Shared component classes (for example `tab-btn`, `tab-btn-active`, `display`) live in the `@layer components` section of `index.css`.

**Rule:** use the token-based Tailwind colors. Never hard-code hex values in components, or dark mode will break.

---

## 12. Types

`src/types/index.ts` mirrors the backend Pydantic schemas:

- `VerificationStatus` (`valid | invalid | risky | unknown`), `RiskLevel`
- `VerifyResponse`, `VerificationChecks`, `CheckStatus`, `MxCheck`, `VerificationGate`
- `HistoryItem`, `HistoryResponse`, `StatsResponse`
- `BulkJobCreateResponse`, `BulkJobStatusResponse`, `BulkResultStatus`, `BulkPreviewRow`, `BulkPreviewResponse`

When you change a backend schema, update this file (or the matching type in `src/api/*.ts`) at the same time. Nothing generates these types automatically.

---

## 13. Build and deployment

`vite.config.ts` splits vendor code into a `react` chunk (react, react-dom, react-router-dom) and a `charts` chunk (recharts), so the browser can cache them across deploys.

| Target | How |
|---|---|
| **Docker + Caddy** (used by `deploy/hostinger`) | `Dockerfile`: `node:20-alpine` runs `npm ci && npm run build` with `VITE_API_BASE_URL=""` (same origin), then the build is copied into `caddy:2-alpine` at `/srv`. The `Caddyfile` gets HTTPS automatically for `$DOMAIN`, proxies `/api/*`, `/health`, `/docs` and `/openapi.json` to `api:8080` (120 s read timeout, 30 MB body limit for uploads), serves the SPA with `try_files … /index.html`, caches `/assets/*` as immutable for 1 year, and sets HSTS, nosniff and referrer-policy headers |
| **Netlify** | `netlify.toml`: Node 20, `npm run build`, publish `dist`, SPA redirect `/* → /index.html`. Set `VITE_API_BASE_URL` to the API URL in Netlify env, and add the Netlify origin to the backend's `FRONTEND_ORIGINS` |
| **Any static host** | `npm run build`, upload `dist/`, configure an SPA fallback to `index.html` |

---

## 14. How-to recipes

**Add a new customer page**
1. Create `src/pages/MyPage.tsx` with a named export.
2. In `App.tsx`, add a `lazy(() => import(...))` entry and a `<Route>` inside the `AppLayout` block.
3. If it needs a nav link, add it to `NAV` in `layouts/AppLayout.tsx`.

**Add a new gated service**
1. Backend: add the ID to `SERVICE_CATALOG` (`backend/app/services/service_access.py`) and protect its endpoint with `require_service("<id>")`.
2. Frontend: add the API function in `src/api/services.ts`.
3. Create the page in `src/pages/services/`, wrapped in `ServiceShell`.
4. Add the route wrapped in `<ServiceRoute service="<id>">` in `App.tsx`.
5. Add an entry to `data/servicesCatalog.ts` (the item and `SERVICE_ROUTES`) so it shows on `/services`.

**Call a new endpoint**: add a typed function in the right `src/api/*.ts` module using `apiRequest<T>()`. Don't call `fetch` directly. After an action that spends credits, call `useCredits().refresh()`.

**Handle out-of-credits**: catch `ApiError` and check `err.status === 402`. Show the message and link to `/pricing` or `/credits`.

---

## 15. Known issues and caveats

1. **The token is stored in `localStorage`.** That is simple, but any XSS could read it. An httpOnly cookie would need backend changes (CSRF handling, cookie auth).
2. **Guards are for UX only.** Every rule is also enforced server-side, so don't treat hiding something in the UI as security.
3. **Warmup and Inbox Placement are simulations** with no backend data. The UI marks them as `preview`.
4. **Unused admin pages:** `AdminCredits.tsx`, `AdminOverview.tsx`, `AdminSessions.tsx` and `AdminSystem.tsx` are not routed.
5. **Fixed currency rates:** `currencies.ts` uses hard-coded conversion rates for display.
6. **No automated tests or linting** in the frontend. `npm run build` (type-check) is the only gate.
7. **History search is exact-match only**, because of server-side email encryption.
8. **Types are maintained by hand** and can drift from the backend schemas.
