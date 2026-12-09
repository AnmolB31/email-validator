import { useEffect, useState } from "react";
import {
  adminListEnterpriseInquiries,
  ENTERPRISE_VOLUMES,
  fetchCreditsMe,
  type EnterpriseInquiry,
  type ComparisonRow,
  type CreditPack,
  type EnterpriseOffer,
  type PlanInfo,
} from "../../api/credits";
import { AdminFreeCreditsEditor } from "../../components/AdminFreeCreditsEditor";
import { AdminPriceEditor } from "../../components/AdminPriceEditor";
import { CurrencySelect } from "../../components/CurrencySelect";
import { LoadingSpinner } from "../../components/LoadingSpinner";
import { PricingPlans } from "../../components/PricingPlans";
import { useCredits } from "../../credits/CreditsContext";
import { Breadcrumbs } from "../../components/Breadcrumbs";

export function AdminPlansPage() {
  const [packs, setPacks] = useState<CreditPack[]>([]);
  const [plans, setPlans] = useState<PlanInfo[]>([]);
  const [enterprise, setEnterprise] = useState<EnterpriseOffer | null>(null);
  const [comparisonRows, setComparisonRows] = useState<ComparisonRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [inquiries, setInquiries] = useState<EnterpriseInquiry[] | null>(null);
  const [catalogVersion, setCatalogVersion] = useState(0);
  const { refresh: refreshCredits } = useCredits();

  useEffect(() => {
    let active = true;
    adminListEnterpriseInquiries()
      .then((res) => active && setInquiries(res.items))
      .catch(() => active && setInquiries([]));
    return () => {
      active = false;
    };
  }, []);

  // Reloads after prices are saved, so the preview below shows what customers see
  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const me = await fetchCreditsMe();
        if (!active) return;
        setPacks(me.packs);
        setPlans(me.plans);
        setEnterprise(me.enterprise ?? null);
        setComparisonRows(me.comparison_rows ?? []);
        setError(null);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Failed to load pricing");
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [catalogVersion]);

  if (loading) {
    return (
      <LoadingSpinner page label="Loading pricing…" />
    );
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-4 border-b border-line pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <Breadcrumbs fallback="Admin" />
          <h1 className="page-title">Plans & pricing</h1>
          <p className="page-subtitle">
            Set the free monthly credits and the prices customers see on the Pricing page. To assign a
            plan, grant packs, or enable services, open a user from the Users page.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <CurrencySelect />
        </div>
      </header>

      {error ? <p className="alert alert-error">{error}</p> : null}

      <AdminFreeCreditsEditor
        onSaved={() => {
          setCatalogVersion((v) => v + 1);
          void refreshCredits();
        }}
      />

      <AdminPriceEditor
        onSaved={() => {
          setCatalogVersion((v) => v + 1);
          void refreshCredits();
        }}
      />

      <section className="space-y-3">
        <div>
          <h2 className="font-display text-xl font-bold tracking-tight">Enterprise requests</h2>
          <p className="mt-1 text-sm text-[var(--ink-mute)]">
            Sent from &ldquo;Contact team&rdquo; on the pricing page. Each one is also emailed to the
            sales contact (or the admin email when none is set).
          </p>
        </div>
        {inquiries === null ? null : inquiries.length === 0 ? (
          <p className="card p-5 text-sm text-[var(--ink-mute)]">No requests yet.</p>
        ) : (
          <div className="card table-wrap">
            <table className="data-table w-full min-w-[760px]">
              <thead>
                <tr>
                  <th>Received</th>
                  <th>Contact</th>
                  <th>Company</th>
                  <th>Monthly volume</th>
                  <th>Message</th>
                </tr>
              </thead>
              <tbody>
                {inquiries.map((q) => (
                  <tr key={q.id}>
                    <td className="whitespace-nowrap">{new Date(q.created_at).toLocaleString()}</td>
                    <td>
                      <p className="font-medium text-[var(--ink)]">{q.name}</p>
                      <a className="text-xs text-[var(--accent-dark)] hover:underline" href={`mailto:${q.email}`}>
                        {q.email}
                      </a>
                    </td>
                    <td>{q.company}</td>
                    <td className="whitespace-nowrap">
                      {ENTERPRISE_VOLUMES.find((v) => v.value === q.monthly_volume)?.label ?? q.monthly_volume}
                    </td>
                    <td className="max-w-[320px] whitespace-pre-line break-words text-xs">{q.message || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <PricingPlans
        plans={plans}
        packs={packs}
        enterprise={enterprise}
        comparisonRows={comparisonRows}
        mode="user"
        showCurrencySelect={false}
        billingNote="Catalog only on this page. Fulfillment happens per customer under Users → Manage. Billed in USD; other currencies are approximate at today's rate."
      />
    </div>
  );
}
