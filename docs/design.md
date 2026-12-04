# Design — Vali-Mail

## 1. Design principles

1. **Brand first** — Vali-Mail is the hero signal on marketing and app chrome.
2. **Explainability over magic** — every score shows reasons and gates.
3. **One job per screen** — Dashboard, Verify, Bulk, History, Services each have a clear purpose.
4. **Trustworthy density** — show enough signal for pros; hide noise behind progressive disclosure.
5. **Light + dark equal** — theme is a first-class product feature, not an afterthought.
6. **Honest uncertainty** — Unknown / skipped SMTP is a valid, styled outcome — never fake confidence.

## 2. Brand

| Token | Guidance |
|-------|----------|
| Name | Vali-Mail |
| Voice | Precise, calm, professional; no hype claims about “100% accurate” |
| Logo | Wordmark + mark in `frontend/public` / `Logo.tsx` |
| Favicon | Present in `frontend/public` |

## 3. Visual system

### 3.1 Theme

- CSS variables driven by `ThemeProvider`
- Modes: `light` | `dark` (persist preference)
- Toggle: accessible control in header (`ThemeToggle`)

### 3.2 Layout

```
┌─────────────────────────────────────────────┐
│ Logo · Nav · Theme                          │
├─────────────────────────────────────────────┤
│ Page title + one supporting sentence        │
│ Primary workspace (form / charts / table)   │
├─────────────────────────────────────────────┤
│ Footer · disclaimer · version               │
└─────────────────────────────────────────────┘
```

- Desktop: spacious SaaS shell
- Mobile: collapse nav; stack cards; full-width CTAs

### 3.3 Component patterns (current)

| Component | Role |
|-----------|------|
| `AppLayout` | Shell, nav, footer |
| `StatusBadge` | valid / invalid / risky / unknown |
| `ScoreMeter` | Visual score |
| `ServiceShell` | Consistent service page frame |
| `EmptyState` / `LoadingSpinner` | Async UX |

### 3.4 Status color semantics

| Status | Meaning | UI cue |
|--------|---------|--------|
| valid | Safe to treat as good quality | Green / success |
| invalid | Do not send | Red / danger |
| risky | Caution (role, disposable, catch-all, etc.) | Amber |
| unknown | Incomplete signal (timeout, blocked SMTP) | Neutral / slate |

## 4. Information architecture (routes)

| Path | Purpose |
|------|---------|
| `/` | Dashboard stats |
| `/verify` | Single verification |
| `/bulk` | CSV jobs |
| `/history` | Past verifications |
| `/services` | Services catalog |
| `/services/*` | Individual tools |
| `/api-docs` | Human API guide (plus backend `/docs`) |

## 5. Key screen specs

### Verify
- Input + CTA
- Result: status, score, send recommendation
- Check cards (syntax, domain, MX, disposable, role, SMTP, catch-all)
- Score reasons list + verification gates
- Enrichment (provider, MX, free email, did-you-mean)

### Bulk
- Drag/drop or file picker (CSV)
- Progress (processed / total, counts by status)
- Download when ready
- Clear errors (size, row limits)

### Dashboard
- Totals and status distribution (charts)
- Shortcuts into Verify / Bulk

## 6. Motion

Use restrained motion (2–3 intentional patterns):

1. Theme cross-fade / color transition
2. Result panel entrance after verify
3. Progress bar animation on bulk jobs

Avoid noise: no perpetual glow, emoji storms, or decorative parallax.

## 7. Accessibility

- Contrast AA for text on both themes
- Focus rings on interactive controls
- Form labels + error text associated with inputs
- Do not rely on color alone for status (badge text + icon)

## 8. Content / microcopy

- Prefer “SMTP inconclusive” over “email doesn’t exist” when unsure
- Always surface request/job IDs on failures when available
- Production footer should include accuracy disclaimer

## 9. Production design upgrades

- Marketing landing (separate from app shell) with brand-forward hero
- Auth screens (sign in / API keys)
- Billing / usage meters
- Empty states for zero-history new accounts
- Design tokens exported as CSS variables + Tailwind theme extension

## 10. Design QA checklist

- [ ] First viewport of landing reads as Vali-Mail (brand test)
- [ ] Light and dark both pass contrast checks
- [ ] Mobile verify + bulk usable without horizontal scroll
- [ ] Status meanings consistent across Dashboard, Verify, History, CSV
- [ ] Loading and error states never blank-screen
