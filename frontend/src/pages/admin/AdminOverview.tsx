import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { fetchAdminOverview, type AdminOverview } from "../../api/auth";
import { KpiGrid, KpiTile } from "../../components/KpiTile";
import { LoadingSpinner } from "../../components/LoadingSpinner";

export function AdminOverviewPage() {
  const [data, setData] = useState<AdminOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const overview = await fetchAdminOverview();
        if (active) {
          setData(overview);
          setError(null);
        }
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Failed to load overview");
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
        <LoadingSpinner label="Loading admin overview…" />
      </div>
    );
  }

  if (error || !data) {
    return <p className="text-sm text-[var(--bad)]">{error || "No data"}</p>;
  }

  const cards = [
    { label: "Total users", value: data.total_users },
    { label: "Active users", value: data.active_users },
    { label: "Admins", value: data.admin_users },
    { label: "Disabled", value: data.disabled_users },
    { label: "Live sessions", value: data.active_sessions },
    { label: "Verifications (all)", value: data.total_verifications },
    { label: "Bulk jobs (all)", value: data.total_bulk_jobs },
  ];

  return (
    <div className="space-y-6">
      <header className="border-b border-line pb-5">
        <p className="text-[11px] font-bold uppercase tracking-[0.22em] text-[var(--accent-dark)]">
          Admin
        </p>
        <h1 className="page-title">Platform overview</h1>
        <p className="page-subtitle">
          This console is for account and system operations. Email checking tools live in the
          product workspace for end users — not mixed into admin navigation.
        </p>
      </header>

      <KpiGrid cols={4}>
        {cards.map((card) => (
          <KpiTile key={card.label} label={card.label} value={card.value.toLocaleString()} />
        ))}
      </KpiGrid>

      <section className="grid gap-4 md:grid-cols-2">
        <div className="card p-5">
          <h2 className="text-sm font-bold uppercase tracking-[0.14em] text-[var(--ink-mute)]">
            Privacy posture
          </h2>
          <p className="mt-3 text-sm text-[var(--ink-soft)]">
            Admin can view all verification PII:{" "}
            <strong>{data.privacy_admin_can_view_all ? "enabled" : "disabled (recommended)"}</strong>
          </p>
          <p className="mt-2 text-xs text-[var(--ink-mute)]">
            With privacy mode on, even admins only see their own verify/history data in the product
            workspace. Counts above are aggregate totals without listing emails.
          </p>
        </div>
        <div className="card p-5">
          <h2 className="text-sm font-bold uppercase tracking-[0.14em] text-[var(--ink-mute)]">
            Runtime
          </h2>
          <ul className="mt-3 space-y-1 text-sm text-[var(--ink-soft)]">
            <li>Environment: {data.environment}</li>
            <li>Version: {data.app_version}</li>
            <li>Database: {data.database}</li>
          </ul>
        </div>
      </section>

      <div className="flex flex-wrap gap-3">
        <Link to="/admin/users" className="btn-primary">
          Manage users
        </Link>
        <Link to="/admin/sessions" className="btn-secondary">
          Review sessions
        </Link>
        <Link to="/verify" className="btn-secondary">
          Open product workspace
        </Link>
      </div>
    </div>
  );
}
