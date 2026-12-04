import { useEffect, useState } from "react";
import { PageHeader } from "../components/PageHeader";
import { Link } from "react-router-dom";
import { CurrencySelect } from "../components/CurrencySelect";
import { PricingPlans } from "../components/PricingPlans";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { useCredits } from "../credits/CreditsContext";
import { useCurrency } from "../currency/CurrencyContext";

export function PricingPage() {
  const { plan, plans, packs, prices, refundUnknown, refresh, balance, outOfCredits } = useCredits();
  const { currency } = useCurrency();
  const [loading, setLoading] = useState(true);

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
            Monthly credit plans plus pay-as-you-go packs.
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
        <span className="text-xs text-ink-mute">
          Prices shown in {currency}, converted from USD.
        </span>
      </div>

      <PricingPlans
        plans={plans}
        packs={packs}
        currentPlan={plan}
        mode="user"
        showCurrencySelect={false}
      />

      <section className="card p-6 sm:p-8">
        <h2 className="font-display text-xl font-bold">Credit costs</h2>
        <p className="mt-1 text-sm text-[var(--ink-mute)]">
          What each action deducts from your wallet
        </p>
        <div className="mt-5 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {Object.entries(prices).map(([key, cost]) => (
            <div
              key={key}
              className="flex items-center justify-between border border-[var(--line)] bg-[var(--bg)] px-4 py-3 text-sm"
            >
              <span className="capitalize text-[var(--ink-soft)]">{key.replace(/_/g, " ")}</span>
              <span className="font-semibold">
                {cost} credit{cost === 1 ? "" : "s"}
              </span>
            </div>
          ))}
        </div>
      </section>

      <section className="grid gap-4 md:grid-cols-3">
        {[
          {
            title: "Fair billing",
            body: "Unknown verification results are refunded. Bulk duplicates are never charged.",
          },
          {
            title: "Hard stop at zero",
            body: "When credits run out, paid services pause until your provider tops you up.",
          },
          {
            title: "Provider assigned",
            body: "Plans and packs are assigned by your account administrator.",
          },
        ].map((item) => (
          <div key={item.title} className="card p-5">
            <h3 className="font-semibold">{item.title}</h3>
            <p className="mt-2 text-sm leading-relaxed text-[var(--ink-mute)]">{item.body}</p>
          </div>
        ))}
      </section>
    </div>
  );
}
