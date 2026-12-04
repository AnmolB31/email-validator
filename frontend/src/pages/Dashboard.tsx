import { FormEvent, useEffect, useState } from "react";
import { PageHeader } from "../components/PageHeader";
import { Link, useNavigate } from "react-router-dom";
import {
  Bar,
  BarChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
} from "recharts";
import { getStats } from "../api/client";
import { EmptyState } from "../components/EmptyState";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { StatusBadge } from "../components/StatusBadge";
import { useCredits } from "../credits/CreditsContext";
import { useAuth } from "../auth/AuthContext";
import type { StatsResponse } from "../types";

export function Dashboard() {
  const { hasService } = useCredits();
  const { user } = useAuth();
  const navigate = useNavigate();
  const [stats, setStats] = useState<StatsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [email, setEmail] = useState("");

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        setLoading(true);
        const data = await getStats();
        if (active) {
          setStats(data);
          setError(null);
        }
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load stats");
        }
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
        <LoadingSpinner label="Loading overview..." />
      </div>
    );
  }

  if (error) {
    return (
      <div className="alert alert-error">
        <p className="font-semibold">Could not load overview</p>
        <p className="mt-1 text-sm">{error}</p>
      </div>
    );
  }

  if (!stats) {
    return (
      <EmptyState
        title="No data yet"
        description="Verify an email or upload a CSV to populate the overview."
      />
    );
  }

  const mix = [
    {
      label: "Valid",
      value: stats.valid_count,
      pct: stats.valid_percent,
      color: "var(--ok)",
    },
    {
      label: "Invalid",
      value: stats.invalid_count,
      pct: stats.invalid_percent,
      color: "var(--bad)",
    },
    {
      label: "Risky",
      value: stats.risky_count,
      pct: stats.risky_percent,
      color: "var(--warn)",
    },
    {
      label: "Unknown",
      value: stats.unknown_count,
      pct: stats.unknown_percent,
      color: "var(--ink-mute)",
    },
  ];

  function onVerify(event: FormEvent) {
    event.preventDefault();
    if (!email.trim()) return;
    navigate("/verify", { state: { email: email.trim() } });
  }

  const firstName = user?.full_name?.trim().split(/\s+/)[0] || "there";
  const activityHasData = stats.activity.some((day) => day.total > 0);
  const summary = [
    { label: "Total checked", value: stats.total_verified, detail: "All-time verifications", color: "var(--accent)" },
    { label: "Valid", value: stats.valid_count, detail: `${stats.valid_percent}% of checks`, color: "var(--ok)" },
    { label: "Needs review", value: stats.risky_count + stats.unknown_count, detail: "Risky or inconclusive", color: "var(--warn)" },
    { label: "Invalid", value: stats.invalid_count, detail: `${stats.invalid_percent}% of checks`, color: "var(--bad)" },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Overview"
        title={`Welcome back, ${firstName}`}
        description="Your email quality at a glance. Verify an address or clean a list."
      />

      <form onSubmit={onVerify} className="card flex flex-col gap-2 p-4 sm:flex-row">
        <input
          className="input flex-1"
          type="text"
          autoComplete="email"
          aria-label="Email to verify"
          placeholder="Enter an email to verify..."
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
        <button type="submit" className="btn-primary shrink-0 sm:min-w-[96px]">
          Verify
        </button>
        {hasService("bulk") ? (
          <Link to="/bulk" className="btn-secondary shrink-0 sm:min-w-[120px]">
            Upload a list
          </Link>
        ) : null}
      </form>

      <section className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        {summary.map((item) => (
          <article
            key={item.label}
            className="card p-4"
          >
            <div className="flex items-center justify-between gap-3">
              <p className="text-xs font-semibold text-[var(--ink-mute)]">{item.label}</p>
              <span className="h-2 w-2 rounded-full" style={{ backgroundColor: item.color }} />
            </div>
            <p className="mt-2 text-[26px] font-bold leading-none tabular-nums">{item.value}</p>
            <p className="mt-2 text-[11px] text-[var(--ink-mute)]">{item.detail}</p>
          </article>
        ))}
      </section>

      <section className="grid gap-3 lg:grid-cols-[1.6fr_1fr]">
        <div className="flex min-h-[230px] flex-col rounded-[var(--radius-lg)] card p-4 sm:min-h-[250px]">
          <div className="flex items-start justify-between gap-4">
            <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-[var(--ink-mute)]">
              14-day volume
            </p>
            <span className="text-xs text-[var(--ink-mute)]">Last 14 days</span>
          </div>
          {activityHasData ? (
            <div className="mt-4 min-h-[170px] flex-1">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={stats.activity} barCategoryGap="14%" margin={{ top: 4, right: 0, bottom: 0, left: 0 }}>
                  <XAxis
                    dataKey="date"
                    axisLine={{ stroke: "var(--line)" }}
                    tickLine={false}
                    tick={false}
                  />
                  <Tooltip
                    cursor={{ fill: "transparent" }}
                    contentStyle={{
                      background: "var(--bg-elevated)",
                      border: "1px solid var(--line)",
                      borderRadius: "8px",
                      fontSize: "12px",
                    }}
                  />
                  <Bar dataKey="total" fill="var(--accent)" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="mt-4 flex flex-1 flex-col items-center justify-center rounded border border-dashed border-[var(--line)] bg-[var(--bg)] px-5 text-center">
              <span className="flex h-9 w-9 items-center justify-center rounded-full bg-[var(--accent-soft)] text-lg font-semibold text-[var(--accent)]" aria-hidden>
                +
              </span>
              <p className="mt-2 text-sm font-semibold">Your activity will appear here</p>
              <p className="mt-1 max-w-sm text-xs text-[var(--ink-mute)]">
                Run a verification to start tracking your 14-day volume.
              </p>
            </div>
          )}
        </div>

        <div className="card p-4">
          <div className="flex items-start justify-between gap-3">
            <div>
              <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-[var(--ink-mute)]">
                List health
              </p>
              <p className="mt-2 text-[28px] font-bold leading-none tabular-nums">
                {Math.round(stats.list_health_score || 0)}
                <span className="ml-1 text-sm font-semibold text-[var(--ink-mute)]">/ 100</span>
              </p>
            </div>
            <span className="rounded-full bg-[var(--bg-soft)] px-2.5 py-1 text-[11px] font-semibold capitalize text-[var(--ink-soft)]">
              {(stats.list_health_label || "no data").replace("_", " ")}
            </span>
          </div>
          <div className="mt-4 grid grid-cols-2 gap-2">
            {mix.map((item) => (
              <div
                key={item.label}
                className="flex min-h-[62px] items-center gap-2 rounded-[var(--radius)] border border-[var(--line)] px-3"
              >
                <span className="h-2 w-2 shrink-0 rounded-full" style={{ backgroundColor: item.color }} />
                <div>
                  <p className="text-[10px] font-bold uppercase tracking-[0.12em] text-[var(--ink-mute)]">
                    {item.label}
                  </p>
                  <p className="mt-0.5 text-xl font-bold tabular-nums">{item.pct}%</p>
                </div>
              </div>
            ))}
          </div>
          <p className="mt-3 text-[11px] text-[var(--ink-mute)]">
            Based on {stats.total_verified} verified {stats.total_verified === 1 ? "address" : "addresses"}
          </p>
        </div>
      </section>

      <section className="grid gap-3 lg:grid-cols-[1.6fr_1fr]">
        <div className="card p-4">
          <div className="mb-2 flex items-center justify-between gap-3">
            <div>
              <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-[var(--ink-mute)]">
                Recent checks
              </p>
              <p className="mt-1 text-xs text-[var(--ink-mute)]">Your latest email verification results</p>
            </div>
            <Link to="/history" className="whitespace-nowrap text-xs font-semibold text-[var(--accent-dark)] hover:underline">
              View history
            </Link>
          </div>
          {stats.recent.length > 0 ? (
            <div className="divide-y divide-[var(--line)]">
              {stats.recent.slice(0, 3).map((row) => (
                <div key={row.id} className="flex items-center justify-between gap-4 py-3">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold">{row.email}</p>
                    <p className="text-xs text-[var(--ink-mute)]">
                      {new Date(row.created_at).toLocaleString()}
                    </p>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="text-sm tabular-nums text-[var(--ink-soft)]">{row.score}</span>
                    <StatusBadge status={row.status} />
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="flex min-h-[92px] items-center justify-between gap-4 rounded bg-[var(--bg)] px-4">
              <div>
                <p className="text-sm font-semibold">No checks yet</p>
                <p className="mt-1 text-xs text-[var(--ink-mute)]">Your verification history will show here.</p>
              </div>
              {hasService("verify") ? (
                <Link to="/verify" className="btn-secondary shrink-0 !px-3 !py-2 text-xs">
                  Verify an email
                </Link>
              ) : null}
            </div>
          )}
        </div>

        <div className="card p-4">
          <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-[var(--ink-mute)]">
            Quick actions
          </p>
          <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-1">
            {hasService("verify") ? (
              <Link to="/verify" className="group rounded border border-[var(--line)] p-3 transition hover:border-[var(--accent)]">
                <p className="text-sm font-semibold group-hover:text-[var(--accent-dark)]">Verify one email</p>
                <p className="mt-1 text-xs text-[var(--ink-mute)]">Check syntax, domain and deliverability signals.</p>
              </Link>
            ) : null}
            {hasService("bulk") ? (
              <Link to="/bulk" className="group rounded border border-[var(--line)] p-3 transition hover:border-[var(--accent)]">
                <p className="text-sm font-semibold group-hover:text-[var(--accent-dark)]">Clean a CSV list</p>
                <p className="mt-1 text-xs text-[var(--ink-mute)]">Upload a list and download the results.</p>
              </Link>
            ) : null}
            {!hasService("verify") && !hasService("bulk") ? (
              <Link to="/services" className="rounded border border-[var(--line)] p-3 text-sm font-semibold hover:border-[var(--accent)]">
                Explore available services
              </Link>
            ) : null}
          </div>
        </div>
      </section>
    </div>
  );
}
