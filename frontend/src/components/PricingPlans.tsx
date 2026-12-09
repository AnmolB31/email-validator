import { useState, type ReactNode } from "react";
import type { ComparisonRow, CreditPack, EnterpriseOffer, PlanId, PlanInfo } from "../api/credits";
import { useCurrency } from "../currency/CurrencyContext";
import { formatMultipleOfMonthlyUsd } from "../currency/currencies";
import { CurrencySelect } from "./CurrencySelect";

type Mode = "user" | "admin";
type Billing = "monthly" | "yearly";
type View = "plans" | "packs";

type Props = {
  plans: PlanInfo[];
  packs: CreditPack[];
  /** Optional "Enterprise: Contact us" row shown under the plans */
  enterprise?: EnterpriseOffer | null;
  /** Rows of the "Compare plans" table; the table is hidden when empty */
  comparisonRows?: ComparisonRow[];
  currentPlan?: PlanId | string | null;
  mode?: Mode;
  billingNote?: string;
  onSelectPlan?: (planId: PlanId) => void;
  onSelectPack?: (packId: string) => void;
  selectedPlanId?: string;
  selectedPackId?: string;
  showCurrencySelect?: boolean;
  /** Opens the "Contact team" form, for Enterprise or for a chosen plan; without it the Enterprise row falls back to email */
  onContactSales?: (plan?: string) => void;
};

const ANNUAL_MONTHS = 10;

function Included({ yes }: { yes: boolean }) {
  return yes ? (
    <span className="font-bold text-[var(--ok)]" aria-label="Included">
      ✓
    </span>
  ) : (
    <span className="text-[var(--ink-mute)]" aria-label="Not included">
      —
    </span>
  );
}

function CheckItem({ children }: { children: ReactNode }) {
  return (
    <li className="flex gap-2">
      <span aria-hidden className="shrink-0 font-bold text-[var(--ok)]">
        ✓
      </span>
      <span>{children}</span>
    </li>
  );
}

const minPositive = (values: (number | null | undefined)[]) => {
  const nums = values.filter((v): v is number => typeof v === "number" && v > 0);
  return nums.length ? Math.min(...nums) : null;
};

const activeCard = "!border-[var(--accent)] shadow-[0_0_0_1px_var(--accent)]";
const idleCard = "hover:!border-[var(--ink-mute)]";
const eyebrow = "text-xs font-bold uppercase tracking-[0.16em] text-[var(--ink-mute)]";

export function PricingPlans({
  plans,
  packs,
  enterprise,
  comparisonRows = [],
  currentPlan,
  mode = "user",
  billingNote,
  onSelectPlan,
  onSelectPack,
  selectedPlanId,
  selectedPackId,
  showCurrencySelect = true,
  onContactSales,
}: Props) {
  const { formatFromUsd, currency } = useCurrency();
  const [view, setView] = useState<View>("plans");
  const [billing, setBilling] = useState<Billing>("monthly");
  const [packId, setPackId] = useState<string | undefined>(selectedPackId);

  const yearly = (usd: number) => formatMultipleOfMonthlyUsd(usd, ANNUAL_MONTHS, currency);
  const money2 = (usd: number) => formatFromUsd(usd, { forceDecimals: 2 });
  const perThousand = (plan: PlanInfo) => (plan.price_per_1000_usd ? money2(plan.price_per_1000_usd) : "—");
  const featureLabel = (key: string) => comparisonRows.find((r) => r.key === key)?.label;

  const planFrom = minPositive(plans.map((p) => p.price_per_1000_usd));
  const packFrom = minPositive(packs.map((p) => p.price_per_1000_usd));
  const maxPlanCredits = Math.max(0, ...plans.map((p) => p.monthly_credits));

  const pack = packs.find((p) => p.id === packId) ?? packs[0];
  const smallestPackPer1000 = packs[0]?.price_per_1000_usd ?? 0;
  const paidPlans = plans.filter((p) => (p.price_usd ?? 0) > 0);
  // The smallest plan that covers this pack's volume every month (largest plan if none does)
  const planForPack = pack
    ? (paidPlans.find((p) => p.monthly_credits >= pack.credits) ?? paidPlans[paidPlans.length - 1])
    : undefined;
  const showPlanHint =
    !!pack && !!planForPack && (planForPack.price_per_1000_usd ?? 0) < (pack.price_per_1000_usd ?? 0);

  const models: {
    key: View;
    kind: string;
    title: string;
    summary: string;
    facts: string[];
    from: number | null;
    bestFor: string;
  }[] = [
    {
      key: "plans",
      kind: "Subscription",
      title: billing === "yearly" ? "Annual plans" : "Monthly plans",
      summary: "A set number of credits every month, at the lowest cost per check.",
      facts: [
        `${plans.length} plans, up to ${maxPlanCredits.toLocaleString()} credits a month`,
        "Credits refill every month, Free included",
        "Pay annually and get 2 months free",
      ],
      from: planFrom,
      bestFor: "Regular list cleaning and steady API traffic",
    },
    {
      key: "packs",
      kind: "Pay as you go",
      title: "Credit packs",
      summary: "Buy credits once and use them whenever you need them.",
      facts: [
        "One-time purchase, no monthly commitment",
        "Pack credits never expire",
        "Top up a plan when you run out mid-month",
      ],
      from: packFrom,
      bestFor: "One-off lists and occasional checks",
    },
  ];

  const currencyControls = (
    <>
      {showCurrencySelect ? <CurrencySelect /> : null}
      <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--ink-mute)]">{currency}</p>
    </>
  );

  return (
    <div className="space-y-10">
      {/* 1. How to pay: subscription or pay as you go */}
      <section aria-label="Ways to pay" className="space-y-3">
        <div role="tablist" aria-label="Pricing model" className="grid gap-4 md:grid-cols-2">
          {models.map((m) => {
            const active = view === m.key;
            return (
              <button
                key={m.key}
                id={`pricing-tab-${m.key}`}
                type="button"
                role="tab"
                aria-selected={active}
                aria-controls={`pricing-panel-${m.key}`}
                onClick={() => setView(m.key)}
                className={["card flex flex-col p-5 text-left transition sm:p-6", active ? activeCard : idleCard].join(
                  " ",
                )}
              >
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="page-eyebrow">{m.kind}</p>
                    <p className="mt-1 font-display text-xl font-bold tracking-tight text-[var(--ink)]">{m.title}</p>
                  </div>
                  <span
                    aria-hidden
                    className={[
                      "mt-1 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border-2",
                      active ? "border-[var(--accent)]" : "border-[var(--line)]",
                    ].join(" ")}
                  >
                    {active ? <span className="h-2.5 w-2.5 rounded-full bg-[var(--accent)]" /> : null}
                  </span>
                </div>
                <p className="mt-2 text-sm text-[var(--ink-soft)]">{m.summary}</p>
                <ul className="mb-5 mt-4 space-y-1.5 text-sm text-[var(--ink-soft)]">
                  {m.facts.map((f) => (
                    <CheckItem key={f}>{f}</CheckItem>
                  ))}
                </ul>
                <div className="mt-auto flex flex-wrap items-end justify-between gap-3 border-t border-[var(--line)] pt-4">
                  <p className="text-xs text-[var(--ink-mute)]">
                    Best for
                    <span className="block text-sm font-medium text-[var(--ink)]">{m.bestFor}</span>
                  </p>
                  {m.from ? (
                    <p className="text-xs text-[var(--ink-mute)] sm:text-right">
                      From
                      <span className="block font-display text-lg font-bold tabular-nums text-[var(--ink)]">
                        {money2(m.from)}
                        <span className="text-xs font-medium text-[var(--ink-mute)]"> / 1,000 checks</span>
                      </span>
                    </p>
                  ) : null}
                </div>
              </button>
            );
          })}
        </div>
        <p className="text-xs text-[var(--ink-mute)]">
          Plans and packs add credits to the same wallet, and every service draws from it.
        </p>
      </section>

      {view === "plans" ? (
        <div id="pricing-panel-plans" role="tabpanel" aria-labelledby="pricing-tab-plans" className="space-y-10">
          {/* 2. Plans */}
          <section className="space-y-5">
            <div className="flex flex-wrap items-end justify-between gap-4">
              <div>
                <h2 className="font-display text-2xl font-bold tracking-tight">
                  {billing === "yearly" ? "Annual plans" : "Monthly plans"}
                </h2>
                <p className="mt-1 max-w-xl text-sm text-[var(--ink-mute)]">
                  {billingNote ||
                    (billing === "yearly"
                      ? "Annual plans are paid once a year, upfront, for 10 × the monthly price. Credits are still added month by month."
                      : "Credits refill every month and unused credits roll over while your plan is active.")}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <div
                  role="group"
                  aria-label="Billing period"
                  className="inline-flex gap-1 rounded-[var(--radius)] border border-[var(--line)] bg-[var(--bg)] p-1"
                >
                  {(
                    [
                      ["monthly", "Monthly"],
                      ["yearly", "Annual"],
                    ] as const
                  ).map(([key, label]) => (
                    <button
                      key={key}
                      type="button"
                      aria-pressed={billing === key}
                      onClick={() => setBilling(key)}
                      className={[
                        "rounded-[var(--radius-sm)] px-3 py-1.5 text-sm font-semibold transition",
                        billing === key
                          ? "bg-[var(--accent-soft)] text-[var(--accent-dark)]"
                          : "text-[var(--ink-mute)] hover:text-[var(--ink)]",
                      ].join(" ")}
                    >
                      {label}
                      {key === "yearly" ? (
                        <span className="ml-1.5 text-[11px] font-bold text-[var(--ok)]">2 months free</span>
                      ) : null}
                    </button>
                  ))}
                </div>
                {currencyControls}
              </div>
            </div>

            <div className="grid gap-4 pt-2 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
              {plans.map((plan, i) => {
                const active = currentPlan === plan.id;
                const selected = selectedPlanId === plan.id;
                const price = plan.price_usd ?? 0;
                const prev = i > 0 ? plans[i - 1] : undefined;
                // "Everything in <previous plan>, plus" what this plan adds
                const highlights = (plan.includes ?? [])
                  .filter((k) => !(prev?.includes ?? []).includes(k))
                  .map(featureLabel)
                  .filter((l): l is string => !!l);
                if (plan.support && plan.support !== prev?.support) highlights.push(`${plan.support} support`);
                if (planFrom && plan.price_per_1000_usd === planFrom) highlights.push("Lowest cost per check");
                return (
                  <article
                    key={plan.id}
                    className={[
                      "card relative flex flex-col p-5 transition",
                      plan.popular || active || selected ? activeCard : idleCard,
                      plan.popular ? "plan-glow" : "",
                    ].join(" ")}
                  >
                    {plan.popular ? (
                      <span className="absolute -top-2.5 left-5 rounded-full bg-[var(--accent)] px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-[0.14em] text-[var(--bg-elevated)]">
                        Most popular
                      </span>
                    ) : null}
                    <div className="flex min-h-[22px] items-center justify-between gap-2">
                      <p className={eyebrow}>{plan.name}</p>
                      {active ? <span className="badge text-[var(--ink-soft)]">Current</span> : null}
                    </div>
                    <p className="mt-1 min-h-[32px] text-xs leading-snug text-[var(--ink-mute)]">{plan.blurb}</p>

                    <div className="mt-4 flex items-baseline gap-1">
                      <span className="font-display text-3xl font-bold tracking-tight">
                        {price === 0 ? formatFromUsd(0) : billing === "yearly" ? yearly(price) : formatFromUsd(price)}
                      </span>
                      <span className="text-sm text-[var(--ink-mute)]">{billing === "yearly" ? "/ yr" : "/ mo"}</span>
                    </div>
                    <p className="mt-1 min-h-[16px] text-xs text-[var(--ink-mute)]">
                      {price === 0
                        ? "Resets on the 1st of each month"
                        : billing === "yearly"
                          ? `Paid once a year, save ${formatMultipleOfMonthlyUsd(price, 12 - ANNUAL_MONTHS, currency)}`
                          : `or ${yearly(price)} / yr`}
                    </p>

                    <div className="mt-4 rounded-[var(--radius)] bg-[var(--bg-soft)] px-3 py-2.5">
                      <p className="font-display text-lg font-bold tabular-nums text-[var(--ink)]">
                        {plan.monthly_credits.toLocaleString()}
                        <span className="text-xs font-medium text-[var(--ink-mute)]"> credits / mo</span>
                      </p>
                      <p className="text-xs text-[var(--ink-mute)]">
                        {plan.price_per_1000_usd ? (
                          <>
                            <span className="font-semibold tabular-nums text-[var(--ink-soft)]">
                              {perThousand(plan)}
                            </span>{" "}
                            per 1,000 checks
                          </>
                        ) : (
                          "No cost per check"
                        )}
                      </p>
                    </div>

                    <div className="mt-4 flex-1">
                      <p className="text-xs font-semibold text-[var(--ink-soft)]">
                        {prev ? `Everything in ${prev.name}, plus` : "Includes"}
                      </p>
                      <ul className="mt-2 space-y-1.5 text-xs text-[var(--ink-soft)]">
                        {highlights.length ? (
                          highlights.map((h) => <CheckItem key={h}>{h}</CheckItem>)
                        ) : (
                          <CheckItem>More credits every month</CheckItem>
                        )}
                      </ul>
                    </div>

                    {mode === "admin" && onSelectPlan ? (
                      <button
                        type="button"
                        className={
                          selected ? "btn-primary mt-5 w-full justify-center" : "btn-secondary mt-5 w-full justify-center"
                        }
                        onClick={() => onSelectPlan(plan.id as PlanId)}
                      >
                        {selected ? "Selected" : `Assign ${plan.name}`}
                      </button>
                    ) : !active && onContactSales ? (
                      <button
                        type="button"
                        className={
                          plan.popular ? "btn-primary mt-5 w-full justify-center" : "btn-secondary mt-5 w-full justify-center"
                        }
                        onClick={() =>
                          onContactSales(
                            `${plan.name} plan${price === 0 ? "" : billing === "yearly" ? " (billed annually)" : " (billed monthly)"}`,
                          )
                        }
                      >
                        Choose plan
                      </button>
                    ) : (
                      <p className="mt-5 border-t border-[var(--line)] pt-3 text-center text-xs text-[var(--ink-mute)]">
                        {active ? "Your active plan" : "Assigned by your provider"}
                      </p>
                    )}
                  </article>
                );
              })}
            </div>
            <p className="text-center text-xs text-[var(--ink-mute)]">
              <span className="font-semibold text-[var(--ink-soft)]">Credit rules:</span> unknown results and
              duplicate emails are free · unused plan credits roll over while your plan is active (and stay 90
              days after you cancel) · pack credits never expire.
            </p>

            {enterprise ? (
              <div className="card grid overflow-hidden !border-[var(--accent)] md:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
                <div className="p-6 sm:p-8">
                  <span className="badge text-[var(--accent-dark)]">{enterprise.name}</span>
                  <h3 className="mt-3 font-display text-2xl font-bold tracking-tight">
                    Need more than {enterprise.min_monthly_credits.toLocaleString()} checks a month?
                  </h3>
                  <p className="mt-2 max-w-xl text-sm text-[var(--ink-mute)]">
                    Get pricing built around your volume, with everything in {plans[plans.length - 1]?.name ?? "every plan"}{" "}
                    and a team that helps you roll out.
                  </p>
                  <ul className="mt-5 grid gap-2 text-sm text-[var(--ink-soft)] sm:grid-cols-2">
                    {enterprise.features.map((f) => (
                      <CheckItem key={f}>{f}</CheckItem>
                    ))}
                  </ul>
                </div>
                <div className="flex flex-col justify-center gap-4 border-t border-[var(--line)] bg-[var(--accent-soft)] p-6 sm:p-8 md:border-l md:border-t-0">
                  <div>
                    <p className={eyebrow}>Pricing</p>
                    <p className="mt-1 font-display text-3xl font-bold tracking-tight">Custom</p>
                    <p className="mt-1 text-sm text-[var(--ink-soft)]">Tailored to your monthly volume</p>
                  </div>
                  {onContactSales ? (
                    <button type="button" className="btn-primary w-full justify-center" onClick={() => onContactSales()}>
                      Contact team
                    </button>
                  ) : enterprise.contact_email ? (
                    <a
                      className="btn-primary w-full justify-center"
                      href={`mailto:${enterprise.contact_email}?subject=${encodeURIComponent("Vali-Mail Enterprise plan")}`}
                    >
                      Contact team
                    </a>
                  ) : (
                    <p className="text-sm font-semibold text-[var(--accent-dark)]">Ask your provider for a quote</p>
                  )}
                  {onContactSales && enterprise.contact_email ? (
                    <p className="text-xs text-[var(--ink-mute)]">
                      Or email{" "}
                      <a className="font-semibold text-[var(--accent-dark)] hover:underline" href={`mailto:${enterprise.contact_email}`}>
                        {enterprise.contact_email}
                      </a>
                    </p>
                  ) : null}
                </div>
              </div>
            ) : null}
          </section>

          {/* 3. Detailed comparison */}
          {comparisonRows.length && plans.length ? (
            <section className="space-y-4">
              <div>
                <h2 className="font-display text-2xl font-bold tracking-tight">Compare plans</h2>
                <p className="mt-1 text-sm text-[var(--ink-mute)]">
                  Every plan side by side. Annual billing is 10 × the monthly price, paid once upfront.
                </p>
              </div>
              <div className="card table-wrap">
                <table className="data-table w-full min-w-[760px] table-fixed">
                  <colgroup>
                    <col className="w-[22%]" />
                    {plans.map((p) => (
                      <col key={p.id} />
                    ))}
                    {enterprise ? <col /> : null}
                  </colgroup>
                  <thead>
                    <tr>
                      <th scope="col">Plan</th>
                      {plans.map((p) => (
                        <th
                          key={p.id}
                          scope="col"
                          className="!text-center"
                          style={p.popular ? { color: "var(--accent-dark)" } : undefined}
                        >
                          {p.name}
                          {currentPlan === p.id ? " · yours" : ""}
                        </th>
                      ))}
                      {enterprise ? (
                        <th scope="col" className="!text-center">
                          {enterprise.name}
                        </th>
                      ) : null}
                    </tr>
                  </thead>
                  <tbody>
                    {(
                      [
                        ["Price / month", (p: PlanInfo) => formatFromUsd(p.price_usd ?? 0), "Contact us"],
                        ["Price / year (annual)", (p: PlanInfo) => yearly(p.price_usd ?? 0), "Contact us"],
                        [
                          "Credits / month",
                          (p: PlanInfo) => p.monthly_credits.toLocaleString(),
                          enterprise ? `${enterprise.min_monthly_credits.toLocaleString()}+` : "",
                        ],
                        ["Cost per 1,000 checks", perThousand, "Custom"],
                      ] as const
                    ).map(([label, value, enterpriseValue]) => (
                      <tr key={label}>
                        <th
                          scope="row"
                          className="border-b border-[var(--line)] px-4 py-3 text-left text-sm font-medium text-[var(--ink)]"
                        >
                          {label}
                        </th>
                        {plans.map((p) => (
                          <td
                            key={p.id}
                            className="text-center font-semibold tabular-nums !text-[var(--ink)]"
                            style={p.popular ? { background: "var(--accent-soft)" } : undefined}
                          >
                            {value(p)}
                          </td>
                        ))}
                        {enterprise ? <td className="text-center">{enterpriseValue}</td> : null}
                      </tr>
                    ))}
                    {comparisonRows.map((row) => (
                      <tr key={row.key}>
                        <th
                          scope="row"
                          className="border-b border-[var(--line)] px-4 py-3 text-left text-sm font-medium text-[var(--ink)]"
                        >
                          {row.label}
                        </th>
                        {plans.map((p) => (
                          <td
                            key={p.id}
                            className="text-center"
                            style={p.popular ? { background: "var(--accent-soft)" } : undefined}
                          >
                            <Included yes={(p.includes ?? []).includes(row.key)} />
                          </td>
                        ))}
                        {enterprise ? (
                          <td className="text-center">
                            <Included yes={(enterprise.includes ?? []).includes(row.key)} />
                          </td>
                        ) : null}
                      </tr>
                    ))}
                    <tr>
                      <th scope="row" className="px-4 py-3 text-left text-sm font-medium text-[var(--ink)]">
                        Support
                      </th>
                      {plans.map((p) => (
                        <td
                          key={p.id}
                          className="text-center"
                          style={p.popular ? { background: "var(--accent-soft)" } : undefined}
                        >
                          {p.support || "—"}
                        </td>
                      ))}
                      {enterprise ? <td className="text-center">{enterprise.support || "—"}</td> : null}
                    </tr>
                  </tbody>
                </table>
              </div>
            </section>
          ) : null}
        </div>
      ) : (
        <section id="pricing-panel-packs" role="tabpanel" aria-labelledby="pricing-tab-packs" className="space-y-5">
          {/* 2. Pay as you go */}
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <h2 className="font-display text-2xl font-bold tracking-tight">Credit packs</h2>
              <p className="mt-1 max-w-xl text-sm text-[var(--ink-mute)]">
                Pay once, the credits go into your wallet, and you use them at your own pace. Pack credits
                never expire, and bigger packs cost less per check.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-3">{currencyControls}</div>
          </div>

          {pack ? (
            <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_340px] lg:items-start">
              <div role="radiogroup" aria-label="Credit pack" className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {packs.map((p) => {
                  const checked = p.id === pack.id;
                  return (
                    <button
                      key={p.id}
                      type="button"
                      role="radio"
                      aria-checked={checked}
                      onClick={() => setPackId(p.id)}
                      className={["card p-4 text-left transition", checked ? activeCard : idleCard].join(" ")}
                    >
                      <div className="flex min-h-[22px] items-center justify-between gap-2">
                        <p className={eyebrow}>{p.name}</p>
                        {p.popular ? <span className="badge text-[var(--accent-dark)]">Best value</span> : null}
                      </div>
                      <p className="mt-2 font-display text-xl font-bold tabular-nums text-[var(--ink)]">
                        {p.credits.toLocaleString()}
                        <span className="text-xs font-medium text-[var(--ink-mute)]"> credits</span>
                      </p>
                      <div className="mt-3 flex items-baseline justify-between gap-2 border-t border-[var(--line)] pt-3">
                        <span className="font-display text-lg font-bold tabular-nums">{formatFromUsd(p.price_usd)}</span>
                        {p.price_per_1000_usd ? (
                          <span className="text-xs text-[var(--ink-mute)]">
                            <span className="font-semibold tabular-nums text-[var(--ink-soft)]">
                              {money2(p.price_per_1000_usd)}
                            </span>{" "}
                            / 1,000 checks
                          </span>
                        ) : null}
                      </div>
                    </button>
                  );
                })}
              </div>

              <aside className="card p-5 lg:sticky lg:top-4" aria-live="polite">
                <p className={eyebrow}>Your pack</p>
                <p className="mt-1 font-display text-xl font-bold">{pack.name}</p>
                <div className="mt-3 flex items-baseline gap-1">
                  <span className="font-display text-4xl font-bold tracking-tight">{formatFromUsd(pack.price_usd)}</span>
                  <span className="text-sm text-[var(--ink-mute)]">one-time</span>
                </div>

                <dl className="mt-4 space-y-2 border-t border-[var(--line)] pt-4 text-sm">
                  <div className="flex justify-between gap-2">
                    <dt className="text-[var(--ink-mute)]">Credits added</dt>
                    <dd className="font-semibold tabular-nums">{pack.credits.toLocaleString()}</dd>
                  </div>
                  {pack.price_per_1000_usd ? (
                    <div className="flex justify-between gap-2">
                      <dt className="text-[var(--ink-mute)]">Per 1,000 checks</dt>
                      <dd className="font-semibold tabular-nums">{money2(pack.price_per_1000_usd)}</dd>
                    </div>
                  ) : null}
                  <div className="flex justify-between gap-2">
                    <dt className="text-[var(--ink-mute)]">Expiry</dt>
                    <dd className="font-semibold text-[var(--ok)]">Never</dd>
                  </div>
                  {pack.id !== packs[0]?.id && smallestPackPer1000 && pack.price_per_1000_usd ? (
                    <div className="flex justify-between gap-2">
                      <dt className="text-[var(--ink-mute)]">vs smallest pack</dt>
                      <dd className="font-semibold text-[var(--ok)]">
                        {Math.round((1 - pack.price_per_1000_usd / smallestPackPer1000) * 100)}% less per check
                      </dd>
                    </div>
                  ) : null}
                </dl>

                {showPlanHint && planForPack ? (
                  <div className="mt-4 rounded-[var(--radius)] bg-[var(--bg-soft)] p-3 text-xs leading-relaxed text-[var(--ink-soft)]">
                    <p className="font-semibold text-[var(--ink)]">Need this much every month?</p>
                    The {planForPack.name} plan gives {planForPack.monthly_credits.toLocaleString()} credits a month for{" "}
                    {formatFromUsd(planForPack.price_usd)}, {perThousand(planForPack)} per 1,000 checks.{" "}
                    <button
                      type="button"
                      className="font-semibold text-[var(--accent-dark)] hover:underline"
                      onClick={() => setView("plans")}
                    >
                      See plans
                    </button>
                  </div>
                ) : null}

                {mode === "admin" && onSelectPack ? (
                  <button
                    type="button"
                    className={
                      selectedPackId === pack.id
                        ? "btn-primary mt-5 w-full justify-center"
                        : "btn-secondary mt-5 w-full justify-center"
                    }
                    onClick={() => onSelectPack(pack.id)}
                  >
                    {selectedPackId === pack.id ? "Selected" : "Grant pack"}
                  </button>
                ) : (
                  <p className="mt-5 border-t border-[var(--line)] pt-3 text-center text-xs text-[var(--ink-mute)]">
                    Packs are added by your provider
                  </p>
                )}
              </aside>
            </div>
          ) : (
            <p className="text-sm text-[var(--ink-mute)]">No packs are available right now.</p>
          )}
        </section>
      )}
    </div>
  );
}
