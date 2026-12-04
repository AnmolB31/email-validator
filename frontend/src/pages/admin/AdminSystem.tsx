import { useEffect, useState } from "react";
import { checkHealth } from "../../api/client";
import { fetchAdminOverview, type AdminOverview } from "../../api/auth";
import { LoadingSpinner } from "../../components/LoadingSpinner";

export function AdminSystemPage() {
  const [overview, setOverview] = useState<AdminOverview | null>(null);
  const [health, setHealth] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const [ov, h] = await Promise.all([fetchAdminOverview(), checkHealth()]);
        if (active) {
          setOverview(ov);
          setHealth(h as unknown as Record<string, unknown>);
          setError(null);
        }
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Failed to load system status");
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
        <LoadingSpinner label="Checking system…" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <header className="border-b border-line pb-5">
        <p className="text-[11px] font-bold uppercase tracking-[0.22em] text-[var(--accent-dark)]">
          Admin
        </p>
        <h1 className="page-title">System</h1>
        <p className="mt-2 text-sm text-[var(--ink-mute)]">
          Health and configuration signals for operators — not validation tooling.
        </p>
      </header>

      {error ? <p className="alert alert-error">{error}</p> : null}

      <section className="card p-5">
        <h2 className="text-sm font-bold uppercase tracking-[0.14em] text-[var(--ink-mute)]">
          API health
        </h2>
        <pre className="mt-3 overflow-x-auto bg-[var(--code-bg)] p-4 text-xs text-[var(--code-fg)]">
          {JSON.stringify(health, null, 2)}
        </pre>
      </section>

      {overview ? (
        <section className="card p-5">
          <h2 className="text-sm font-bold uppercase tracking-[0.14em] text-[var(--ink-mute)]">
            Config snapshot
          </h2>
          <ul className="mt-3 space-y-1 text-sm text-[var(--ink-soft)]">
            <li>App version: {overview.app_version}</li>
            <li>Environment: {overview.environment}</li>
            <li>Database: {overview.database}</li>
            <li>
              Privacy admin PII bypass:{" "}
              {overview.privacy_admin_can_view_all ? "on" : "off"}
            </li>
          </ul>
        </section>
      ) : null}
    </div>
  );
}
