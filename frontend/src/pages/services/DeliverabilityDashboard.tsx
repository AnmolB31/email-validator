import { FormEvent, useEffect, useState } from "react";
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";
import { fetchDeliverabilityStats, runServerTest, type ServerTestResponse } from "../../api/services";
import { EmptyState } from "../../components/EmptyState";
import { KpiGrid, KpiTile } from "../../components/KpiTile";
import { LoadingSpinner } from "../../components/LoadingSpinner";
import { ServiceShell } from "../../components/ServiceShell";
import type { StatsResponse } from "../../types";

const COLORS = ["#059669", "#e11d48", "#d97706", "#64748b"];

export function DeliverabilityDashboard() {
  const [stats, setStats] = useState<StatsResponse | null>(null);
  const [auth, setAuth] = useState<ServerTestResponse | null>(null);
  const [domain, setDomain] = useState("gmail.com");
  const [loading, setLoading] = useState(true);
  const [authLoading, setAuthLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const data = await fetchDeliverabilityStats();
        if (active) setStats(data);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Failed to load stats");
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  async function onAuth(e: FormEvent) {
    e.preventDefault();
    if (!domain.trim() || authLoading) return;
    setAuthLoading(true);
    try {
      setAuth(await runServerTest(domain.trim()));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Auth check failed");
    } finally {
      setAuthLoading(false);
    }
  }

  const pie = stats
    ? [
        { name: "Valid", value: stats.valid_count },
        { name: "Invalid", value: stats.invalid_count },
        { name: "Risky", value: stats.risky_count },
        { name: "Unknown", value: stats.unknown_count },
      ].filter((d) => d.value > 0)
    : [];

  return (
    <ServiceShell
      title="Deliverability Dashboard"
      subtitle="Combine list-quality outcomes with live domain authentication health in one overview."
    >
      {loading ? (
        <div className="card p-6"><LoadingSpinner label="Loading deliverability metrics..." /></div>
      ) : error && !stats ? (
        <div className="card border-bad bg-bad-soft p-5 text-bad">{error}</div>
      ) : (
        <>
          <KpiGrid cols={4}>
            <KpiTile label="Verified" value={stats?.total_verified ?? 0} tone="accent" />
            <KpiTile label="Valid %" value={`${stats?.valid_percent ?? 0}%`} tone="good" />
            <KpiTile label="Risky %" value={`${stats?.risky_percent ?? 0}%`} tone="warn" />
            <KpiTile label="Unknown %" value={`${stats?.unknown_percent ?? 0}%`} />
          </KpiGrid>

          <section className="grid gap-6 lg:grid-cols-2">
            <div className="card p-5">
              <h2 className="font-display text-lg font-semibold text-ink">List quality mix</h2>
              {pie.length === 0 ? (
                <div className="mt-4">
                  <EmptyState title="No validations yet" description="Run Verify or Bulk to populate this chart." />
                </div>
              ) : (
                <div className="mt-4 h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie data={pie} dataKey="value" nameKey="name" innerRadius={55} outerRadius={90}>
                        {pie.map((_, i) => (
                          <Cell key={i} fill={COLORS[i % COLORS.length]} />
                        ))}
                      </Pie>
                      <Tooltip />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>

            <div className="card p-5">
              <h2 className="font-display text-lg font-semibold text-ink">Domain auth pulse</h2>
              <form onSubmit={onAuth} className="mt-3 flex flex-col gap-3 sm:flex-row">
                <input className="input" value={domain} onChange={(e) => setDomain(e.target.value)} />
                <button className="btn-primary" disabled={authLoading}>{authLoading ? "..." : "Check"}</button>
              </form>
              {auth ? (
                <div className="mt-4 space-y-3">
                  <p className="text-sm text-ink-soft">
                    {auth.domain}: grade <strong>{auth.grade}</strong> ({auth.score}/100)
                  </p>
                  <div className="grid grid-cols-2 gap-2 text-sm">
                    <AuthCell ok={auth.mx.ok} label="MX" />
                    <AuthCell ok={auth.spf.ok} label="SPF" />
                    <AuthCell ok={auth.dkim.ok} label="DKIM" />
                    <AuthCell ok={auth.dmarc.ok} label="DMARC" />
                  </div>
                </div>
              ) : (
                <p className="mt-4 text-sm text-ink-mute">Check a sending domain to overlay auth health.</p>
              )}
            </div>
          </section>
        </>
      )}
    </ServiceShell>
  );
}

function AuthCell({ ok, label }: { ok: boolean; label: string }) {
  return (
    <div className={`rounded-lg px-3 py-2 ${ok ? "bg-ok-soft text-ok" : "bg-bad-soft text-bad"}`}>
      {label}: {ok ? "OK" : "Issue"}
    </div>
  );
}
