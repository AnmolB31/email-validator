import { useEffect, useState } from "react";
import { PageHeader } from "../components/PageHeader";
import { Link } from "react-router-dom";
import { fetchCreditLedger, type CreditLedgerItem } from "../api/credits";
import { CurrencySelect } from "../components/CurrencySelect";
import { KpiGrid, KpiTile } from "../components/KpiTile";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { useCredits } from "../credits/CreditsContext";
import { useCurrency } from "../currency/CurrencyContext";

export function CreditsPage() {
  const { balance, plan, plans, refresh, outOfCredits, planCredits, planCreditsExpireAt } = useCredits();
  const { formatFromUsd } = useCurrency();
  const [items, setItems] = useState<CreditLedgerItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        await refresh();
        const ledger = await fetchCreditLedger(1, 30);
        if (active) {
          setItems(ledger.items);
          setError(null);
        }
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Failed to load credits");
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
        <LoadingSpinner label="Loading wallet…" />
      </div>
    );
  }

  const currentPlan = plans.find((p) => p.id === plan);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Billing"
        title="Credits"
        description="Your live balance and every credit movement on your account."
        actions={
          <>
            <CurrencySelect />
            <Link to="/pricing" className="btn-primary">
              View pricing
            </Link>
          </>
        }
      />

      {error ? <p className="alert alert-error">{error}</p> : null}
      {planCreditsExpireAt && planCredits > 0 ? (
        <div className="alert">
          Your plan was cancelled. {planCredits.toLocaleString()} unused plan credit(s) stay usable until{" "}
          {new Date(planCreditsExpireAt).toLocaleDateString(undefined, { dateStyle: "medium" })}. Pack credits never
          expire.
        </div>
      ) : null}
      {outOfCredits ? (
        <div className="alert alert-error">
          You are out of credits. Paid actions are paused — ask your provider for a plan or pack.
        </div>
      ) : null}

      <KpiGrid cols={2}>
        <KpiTile
          label="Available credits"
          value={(balance ?? 0).toLocaleString()}
          tone={outOfCredits ? "bad" : "accent"}
        />
        <KpiTile
          label="Current plan"
          value={<span className="capitalize">{plan ?? "free"}</span>}
          hint={
            currentPlan
              ? `${currentPlan.monthly_credits.toLocaleString()} credits / month${
                  currentPlan.price_usd != null
                    ? ` · ${formatFromUsd(currentPlan.price_usd)}/mo`
                    : ""
                }`
              : undefined
          }
        />
      </KpiGrid>

      <section className="card">
        <div className="flex items-center justify-between border-b border-[var(--line)] px-5 py-3">
          <h2 className="text-sm font-bold uppercase tracking-[0.14em] text-[var(--ink-mute)]">
            Recent ledger
          </h2>
          <Link to="/pricing" className="text-xs font-semibold text-[var(--accent-dark)]">
            See plans →
          </Link>
        </div>
        {items.length === 0 ? (
          <p className="p-5 text-sm text-[var(--ink-mute)]">No credit movements yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] text-left text-sm">
              <thead className="border-b border-[var(--line)] text-xs uppercase tracking-wide text-[var(--ink-mute)]">
                <tr>
                  <th className="px-5 py-3">When</th>
                  <th className="px-3 py-3">Delta</th>
                  <th className="px-3 py-3">Balance</th>
                  <th className="px-3 py-3">Reason</th>
                </tr>
              </thead>
              <tbody>
                {items.map((row) => (
                  <tr key={row.id} className="border-b border-[var(--line)] last:border-0">
                    <td className="px-5 py-3 text-[var(--ink-soft)]">
                      {new Date(row.created_at).toLocaleString()}
                    </td>
                    <td
                      className={`px-3 py-3 font-semibold ${
                        row.delta < 0 ? "text-[var(--bad)]" : "text-[var(--ok)]"
                      }`}
                    >
                      {row.delta > 0 ? `+${row.delta}` : row.delta}
                    </td>
                    <td className="px-3 py-3">{row.balance_after.toLocaleString()}</td>
                    <td className="px-3 py-3 text-[var(--ink-soft)]">{row.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
