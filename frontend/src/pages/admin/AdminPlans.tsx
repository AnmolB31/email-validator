import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { fetchCreditsMe, type CreditPack, type PlanInfo } from "../../api/credits";
import { CurrencySelect } from "../../components/CurrencySelect";
import { LoadingSpinner } from "../../components/LoadingSpinner";
import { PricingPlans } from "../../components/PricingPlans";

export function AdminPlansPage() {
  const [packs, setPacks] = useState<CreditPack[]>([]);
  const [plans, setPlans] = useState<PlanInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const me = await fetchCreditsMe();
        if (!active) return;
        setPacks(me.packs);
        setPlans(me.plans);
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
  }, []);

  if (loading) {
    return (
      <div className="py-16">
        <LoadingSpinner label="Loading pricing…" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-4 border-b border-line pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="page-eyebrow">Admin</p>
          <h1 className="page-title">Plans & pricing</h1>
          <p className="page-subtitle">
            Public pricing catalog shown to customers. To assign a plan, grant packs, or enable
            services, open a user from the Users page.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <CurrencySelect />
          <Link to="/admin/users" className="btn-primary">
            Manage users
          </Link>
        </div>
      </header>

      {error ? <p className="alert alert-error">{error}</p> : null}

      <PricingPlans
        plans={plans}
        packs={packs}
        mode="user"
        showCurrencySelect={false}
        billingNote="Catalog only on this page. Fulfillment happens per customer under Users → Manage. Amounts convert from USD for display (INR default)."
      />
    </div>
  );
}
