import { useEffect, useState } from "react";
import { PageHeader } from "../components/PageHeader";
import { Link } from "react-router-dom";
import { CurrencySelect } from "../components/CurrencySelect";
import { EnterpriseContactModal } from "../components/EnterpriseContactModal";
import { PricingPlans } from "../components/PricingPlans";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { useCredits } from "../credits/CreditsContext";
import { useCurrency } from "../currency/CurrencyContext";

export function PricingPage() {
  const { plan, plans, enterprise, comparisonRows, packs, prices, refundUnknown, refresh, balance, outOfCredits } = useCredits();
  const { currency } = useCurrency();
  const [loading, setLoading] = useState(true);
  const [contactOpen, setContactOpen] = useState(false);
  const [contactPlan, setContactPlan] = useState<string | undefined>();

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        await refresh();
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [refresh]);

  if (loading) {
    return (
      <div className="py-16">
        <LoadingSpinner label="Loading pricing…" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Pricing"
        title="Plans & credits"
        description={
          <>
            Subscribe for the lowest price per check, or buy a one-time pack that never expires.
            {refundUnknown ? " Unknown results are never charged." : null} Plans and packs are
            assigned by your account administrator.
          </>
        }
        actions={
          <>
            <CurrencySelect />
            <Link to="/credits" className="btn-secondary">
              Wallet & ledger
            </Link>
          </>
        }
      />

      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="badge bg-surface-soft text-ink-soft">
          Balance: {(balance ?? 0).toLocaleString()} credits
        </span>
        <span className="badge bg-accent-soft text-accent-dark">Plan: {plan || "free"}</span>
        {outOfCredits ? <span className="badge bg-bad-soft text-bad">Out of credits</span> : null}
        {currency !== "USD" ? (
          <span className="text-xs text-ink-mute">
            Billed in USD. Local amount is approximate and based on today&apos;s rate.{" "}
            <a href="https://www.exchangerate-api.com" target="_blank" rel="noreferrer" className="underline">
              Rates By Exchange Rate API
            </a>
          </span>
        ) : null}
      </div>

      <PricingPlans
        plans={plans}
        packs={packs}
        enterprise={enterprise}
        comparisonRows={comparisonRows}
        currentPlan={plan}
        mode="user"
        showCurrencySelect={false}
        onContactSales={(chosen) => {
          setContactPlan(chosen);
          setContactOpen(true);
        }}
      />
      <EnterpriseContactModal open={contactOpen} plan={contactPlan} onClose={() => setContactOpen(false)} />

      <section className="card grid gap-8 p-6 sm:p-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
        <div>
          <h2 className="font-display text-2xl font-bold tracking-tight">How credits work</h2>
          <ol className="mt-5 space-y-4">
            {[
              ["Get credits", "From a monthly plan or a one-time pack. Both go into the same wallet."],
              ["Run checks", "Each action deducts the credits shown in the list."],
              [
                "Pay only for answers",
                `${refundUnknown ? "Unknown verification results are refunded. " : ""}Bulk duplicates are never charged.`,
              ],
            ].map(([title, body], i) => (
              <li key={title} className="flex gap-3">
                <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[var(--accent-soft)] text-xs font-bold text-[var(--accent-dark)]">
                  {i + 1}
                </span>
                <div>
                  <p className="font-semibold">{title}</p>
                  <p className="mt-0.5 text-sm text-[var(--ink-mute)]">{body}</p>
                </div>
              </li>
            ))}
          </ol>
        </div>
        <div>
          <p className="section-title">Credit cost per action</p>
          <dl className="mt-3 divide-y divide-[var(--line)] rounded-[var(--radius)] border border-[var(--line)]">
            {Object.entries(prices).map(([key, cost]) => (
              <div key={key} className="flex items-center justify-between px-4 py-2.5 text-sm">
                <dt className="capitalize text-[var(--ink-soft)]">{key.replace(/_/g, " ")}</dt>
                <dd className="font-semibold tabular-nums">
                  {cost} credit{cost === 1 ? "" : "s"}
                </dd>
              </div>
            ))}
          </dl>
        </div>
      </section>

      <section className="space-y-4">
        <h2 className="font-display text-2xl font-bold tracking-tight">Questions</h2>
        <div className="card divide-y divide-[var(--line)]">
          {[
            [
              "Should I choose a plan or a pack?",
              "Choose a plan if you verify every month: it costs less per check and paid plans refill automatically. Choose a pack for a one-off list or to top up mid-month: you pay once and the credits never expire.",
            ],
            [
              "Can I have a plan and packs at the same time?",
              "Yes. Both add credits to the same wallet, and a plan refill adds to your balance instead of replacing it. Plan credits are used first, so your pack credits last longest.",
            ],
            [
              "Do unused credits roll over?",
              "Yes. Unused plan credits carry over to the next month for as long as your plan is active. If you cancel, they stay usable for 90 days. Pack credits never expire.",
            ],
            [
              "How does annual billing work?",
              "An annual plan costs 10 × the monthly price, paid once upfront, so you get 12 months for the price of 10. Your credits are still added month by month, not all at once.",
            ],
            [
              "What do I get on the Free plan?",
              "Your credits are topped back up to the Free allowance on the 1st of every month; unused free credits do not roll over. Bulk files are limited to 1,000 rows. Verify your email address to start using your credits.",
            ],
            ...(refundUnknown
              ? [["Am I charged for unknown results?", "No. Unknown verification results are refunded, and bulk duplicates are never charged."]]
              : []),
            ["What happens when I run out of credits?", "Paid services pause until your provider tops you up."],
            [
              "How do I get a plan or a pack?",
              "Press Choose plan on the plan you want and our team will set it up on your account. Packs are added by your account administrator. For more than the largest plan, ask about Enterprise pricing.",
            ],
          ].map(([q, a]) => (
            <details key={q} className="group px-5 py-4">
              <summary className="flex cursor-pointer list-none items-center justify-between gap-4 font-semibold [&::-webkit-details-marker]:hidden">
                {q}
                <span aria-hidden className="text-lg leading-none text-[var(--ink-mute)] transition group-open:rotate-45">
                  +
                </span>
              </summary>
              <p className="mt-2 max-w-3xl text-sm leading-relaxed text-[var(--ink-mute)]">{a}</p>
            </details>
          ))}
        </div>
      </section>
    </div>
  );
}
