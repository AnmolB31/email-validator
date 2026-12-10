import { useEffect, useMemo, useState, type ReactNode } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  fetchAdminAnalytics,
  type AdminAnalytics,
  type AdminAnalyticsInsight,
  type AdminRevenue,
} from "../../api/auth";
import { CurrencySelect } from "../../components/CurrencySelect";
import { KpiGrid, KpiTile } from "../../components/KpiTile";
import { LoadingSpinner } from "../../components/LoadingSpinner";
import { useCurrency } from "../../currency/CurrencyContext";
import { Breadcrumbs } from "../../components/Breadcrumbs";

const STATUS_COLORS: Record<string, string> = {
  valid: "#059669",
  invalid: "#e11d48",
  risky: "#d97706",
  unknown: "#71717a",
};

const PLAN_COLORS = ["#a1a1aa", "#0d9488", "#0284c8", "#475569", "#14b8a6"];
const SERVICE_COLORS = ["#0d9488", "#0284c8", "#475569", "#d97706", "#e11d48", "#64748b"];

function insightTone(severity: AdminAnalyticsInsight["severity"]) {
  switch (severity) {
    case "positive":
      return "border-l-[var(--ok)]";
    case "warning":
      return "border-l-[var(--warn)]";
    case "critical":
      return "border-l-[var(--bad)]";
    default:
      return "border-l-[var(--accent)]";
  }
}

/** Money metrics next to the usage cards. Billed in USD; shown in the selected currency. */
function RevenueKpis({ revenue: r }: { revenue: AdminRevenue }) {
  const { formatFromUsd, currency } = useCurrency();
  const money = (usd: number | null) => (usd == null ? "—" : formatFromUsd(usd));
  const inUsd = (usd: number) =>
    currency === "USD" ? null : `$${usd.toLocaleString("en-US", { maximumFractionDigits: 2 })} USD`;
  const pct = (rate: number | null) => (rate == null ? "—" : `${rate}%`);
  const period = `${r.window_days}d`;
  const cost = r.cost_per_1000_checks_usd;

  return (
    <section aria-labelledby="revenue-title" className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="revenue-title" className="section-title">
          Revenue
          <span className="ml-2 font-normal normal-case tracking-normal text-[var(--ink-mute)]">
            Billed in USD · rates over the last {r.window_days} days
          </span>
        </h2>
        <CurrencySelect compact />
      </div>
      <KpiGrid cols={8}>
        <KpiTile label="MRR" value={money(r.mrr_usd)} hint={inUsd(r.mrr_usd) ?? "Monthly recurring"} tone="accent" />
        <KpiTile label="ARR" value={money(r.arr_usd)} hint={inUsd(r.arr_usd) ?? "MRR × 12"} />
        <KpiTile label="Paying" value={r.paying_customers.toLocaleString()} hint="Customers" />
        <KpiTile label="ARPC" value={money(r.arpc_usd)} hint="Per customer / mo" />
        <KpiTile
          label="Churn"
          value={pct(r.churn_rate)}
          hint={`${r.churned_customers} lost · ${period}`}
          tone={r.churn_rate == null ? "neutral" : r.churn_rate <= 5 ? "good" : r.churn_rate <= 10 ? "warn" : "bad"}
        />
        <KpiTile
          label="Free → paid"
          value={pct(r.conversion_rate)}
          hint={`${r.converted_customers} converted · ${period}`}
        />
        <KpiTile
          label="Prepaid"
          value={r.unused_prepaid_credits.toLocaleString()}
          hint="Unused credits"
        />
        <KpiTile
          label="Cost / 1k"
          value={cost == null ? "—" : formatFromUsd(cost, { forceDecimals: 2 })}
          hint={
            r.monthly_cost_usd == null
              ? "Cost not set"
              : r.checks === 0
                ? `No checks · ${period}`
                : `Price from ${formatFromUsd(r.lowest_price_per_1000_usd, { forceDecimals: 2 })}`
          }
          tone={cost == null ? "neutral" : cost < r.lowest_price_per_1000_usd ? "good" : "bad"}
        />
      </KpiGrid>
      {r.monthly_cost_usd == null ? (
        <p className="text-xs text-[var(--ink-mute)]">
          Set MONTHLY_INFRA_COST_USD (your monthly running cost) on the server to see the cost per 1,000 checks.
        </p>
      ) : null}
    </section>
  );
}

function CollapsibleSection({
  id,
  title,
  summary,
  open,
  onToggle,
  children,
}: {
  id: string;
  title: string;
  summary?: string;
  open: boolean;
  onToggle: () => void;
  children: ReactNode;
}) {
  return (
    <section className="card">
      <button
        type="button"
        className="flex w-full items-center justify-between gap-3 px-4 py-2.5 text-left transition hover:bg-[var(--bg-soft)]"
        onClick={onToggle}
        aria-expanded={open}
        aria-controls={`analytics-panel-${id}`}
      >
        <div className="min-w-0">
          <h2 className="text-sm font-bold text-[var(--ink)]">{title}</h2>
          {summary ? (
            <p className="mt-0.5 truncate text-[11px] text-[var(--ink-mute)]">{summary}</p>
          ) : null}
        </div>
        <span
          className={[
            "grid h-6 w-6 shrink-0 place-items-center border border-[var(--line)] text-xs font-bold text-[var(--ink-mute)]",
            open ? "bg-accent-soft text-accent-dark" : "",
          ].join(" ")}
          aria-hidden
        >
          {open ? "−" : "+"}
        </span>
      </button>
      {open ? (
        <div id={`analytics-panel-${id}`} className="border-t border-[var(--line)] px-4 py-4">
          {children}
        </div>
      ) : null}
    </section>
  );
}

function ChartBlock({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: string;
  children: ReactNode;
}) {
  return (
    <div className="min-w-0">
      <h3 className="text-[10px] font-bold uppercase tracking-[0.14em] text-[var(--ink-mute)]">
        {title}
      </h3>
      {subtitle ? <p className="mt-0.5 text-[11px] text-[var(--ink-mute)]">{subtitle}</p> : null}
      <div className="mt-2 h-44 w-full sm:h-48">{children}</div>
    </div>
  );
}

type SectionId = "insights" | "trends" | "mix" | "quality" | "archive";

export function AdminAnalyticsPage() {
  const [data, setData] = useState<AdminAnalytics | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [openSections, setOpenSections] = useState<Record<SectionId, boolean>>({
    insights: true,
    trends: false,
    mix: false,
    quality: false,
    archive: false,
  });

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const analytics = await fetchAdminAnalytics();
        if (active) {
          setData(analytics);
          setError(null);
          if ((analytics.recent_deletions?.length ?? 0) > 0) {
            setOpenSections((prev) => ({ ...prev, archive: true }));
          }
        }
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Failed to load analytics");
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const planChart = useMemo(() => {
    if (!data) return [];
    return Object.entries(data.plan_distribution).map(([name, value]) => ({
      name: name.charAt(0).toUpperCase() + name.slice(1),
      value,
    }));
  }, [data]);

  const statusChart = useMemo(() => {
    if (!data) return [];
    return Object.entries(data.status_distribution).map(([name, value]) => ({
      name: name.charAt(0).toUpperCase() + name.slice(1),
      value,
      fill: STATUS_COLORS[name] || "#71717a",
    }));
  }, [data]);

  const activityChart = useMemo(() => {
    if (!data) return [];
    return data.activity_14d.map((d) => ({
      ...d,
      label: d.date.slice(5),
    }));
  }, [data]);

  const burnChart = useMemo(() => {
    if (!data) return [];
    return data.credits_burn_14d.map((d) => ({
      ...d,
      label: d.date.slice(5),
    }));
  }, [data]);

  const servicesChart = useMemo(() => {
    if (!data) return [];
    return data.top_services.map((row) => ({
      service: row.service,
      events: row.count,
      credits: row.credits ?? row.count,
    }));
  }, [data]);

  function toggle(id: SectionId) {
    setOpenSections((prev) => ({ ...prev, [id]: !prev[id] }));
  }

  function expandAll() {
    setOpenSections({
      insights: true,
      trends: true,
      mix: true,
      quality: true,
      archive: true,
    });
  }

  function collapseAll() {
    setOpenSections({
      insights: false,
      trends: false,
      mix: false,
      quality: false,
      archive: false,
    });
  }

  if (loading) {
    return (
      <LoadingSpinner page label="Loading analytics…" />
    );
  }

  if (error || !data) {
    return <p className="text-sm text-[var(--bad)]">{error || "No data"}</p>;
  }

  const activePct = data.end_users
    ? Math.round((data.active_users_7d / data.end_users) * 100)
    : 0;
  const deletedCount = data.deleted_users_total ?? 0;
  const usersEver = data.users_ever ?? data.end_users;

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-4 border-b border-line pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <Breadcrumbs fallback="Admin" />
          <h1 className="page-title">Analytics</h1>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-secondary btn-sm" onClick={expandAll}>
            Expand all
          </button>
          <button type="button" className="btn-secondary btn-sm" onClick={collapseAll}>
            Collapse all
          </button>
        </div>
      </header>

      <KpiGrid cols={8}>
        <KpiTile
          label="Live customers"
          value={data.end_users.toLocaleString()}
          hint={`+${data.new_users_14d} · 14d`}
          tone="accent"
        />
        <KpiTile
          label="Active 7d"
          value={data.active_users_7d.toLocaleString()}
          hint={data.end_users ? `${activePct}% of live` : "—"}
          tone={activePct >= 40 ? "good" : activePct > 0 ? "warn" : "neutral"}
        />
        <KpiTile
          label="Verifications"
          value={data.verifications_total.toLocaleString()}
          hint={`${data.verifications_14d.toLocaleString()} · 14d`}
        />
        <KpiTile
          label="Utilization"
          value={`${data.utilization_rate}%`}
          hint={`${data.credits_spent_total.toLocaleString()} spent`}
          tone={
            data.utilization_rate >= 50 ? "good" : data.utilization_rate >= 20 ? "warn" : "neutral"
          }
        />
        <KpiTile
          label="Users ever"
          value={usersEver.toLocaleString()}
          hint={`${deletedCount} deleted`}
        />
        <KpiTile
          label="Bulk jobs"
          value={data.bulk_jobs_total.toLocaleString()}
          hint={`${data.bulk_jobs_14d.toLocaleString()} · 14d`}
        />
        <KpiTile
          label="Paid mix"
          value={`${data.paid_plan_percent}%`}
          hint="Paid plans"
          tone={data.paid_plan_percent >= 40 ? "good" : "warn"}
        />
        <KpiTile
          label="Wallet bal."
          value={data.credits_in_wallets.toLocaleString()}
          hint={`Avg ${data.avg_credits_per_user}`}
        />
      </KpiGrid>

      <RevenueKpis revenue={data.revenue} />

      <div className="space-y-2">
        <CollapsibleSection
          id="insights"
          title="Business insights"
          summary={`${data.insights.length} signals`}
          open={openSections.insights}
          onToggle={() => toggle("insights")}
        >
          <div className="grid gap-2 lg:grid-cols-2">
            {data.insights.map((insight) => (
              <article
                key={`${insight.title}-${insight.severity}`}
                className={`border border-[var(--line)] border-l-[3px] bg-[var(--bg)] px-3 py-2.5 ${insightTone(insight.severity)}`}
              >
                <div className="flex items-baseline justify-between gap-2">
                  <h3 className="text-sm font-bold text-[var(--ink)]">{insight.title}</h3>
                  <span className="shrink-0 text-[10px] font-bold uppercase tracking-[0.12em] text-[var(--ink-mute)]">
                    {insight.severity}
                  </span>
                </div>
                <p className="mt-1 text-xs leading-relaxed text-[var(--ink-soft)]">{insight.detail}</p>
              </article>
            ))}
          </div>
        </CollapsibleSection>

        <CollapsibleSection
          id="trends"
          title="14-day trends"
          summary="Volume & credit burn"
          open={openSections.trends}
          onToggle={() => toggle("trends")}
        >
          <div className="grid gap-5 lg:grid-cols-2">
            <ChartBlock title="Verification volume" subtitle="Outcomes by day">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={activityChart} margin={{ top: 4, right: 4, left: -12, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--line)" />
                  <XAxis dataKey="label" tick={{ fontSize: 10 }} stroke="var(--ink-mute)" />
                  <YAxis allowDecimals={false} tick={{ fontSize: 10 }} stroke="var(--ink-mute)" />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Area
                    type="monotone"
                    dataKey="valid"
                    stackId="1"
                    stroke={STATUS_COLORS.valid}
                    fill={STATUS_COLORS.valid}
                    fillOpacity={0.75}
                  />
                  <Area
                    type="monotone"
                    dataKey="risky"
                    stackId="1"
                    stroke={STATUS_COLORS.risky}
                    fill={STATUS_COLORS.risky}
                    fillOpacity={0.75}
                  />
                  <Area
                    type="monotone"
                    dataKey="unknown"
                    stackId="1"
                    stroke={STATUS_COLORS.unknown}
                    fill={STATUS_COLORS.unknown}
                    fillOpacity={0.75}
                  />
                  <Area
                    type="monotone"
                    dataKey="invalid"
                    stackId="1"
                    stroke={STATUS_COLORS.invalid}
                    fill={STATUS_COLORS.invalid}
                    fillOpacity={0.75}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </ChartBlock>

            <ChartBlock title="Credit economy" subtitle="Granted vs spent">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={burnChart} margin={{ top: 4, right: 4, left: -12, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--line)" />
                  <XAxis dataKey="label" tick={{ fontSize: 10 }} stroke="var(--ink-mute)" />
                  <YAxis allowDecimals={false} tick={{ fontSize: 10 }} stroke="var(--ink-mute)" />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Line type="monotone" dataKey="granted" stroke="#0284c8" strokeWidth={2} dot={false} />
                  <Line type="monotone" dataKey="spent" stroke="#0d9488" strokeWidth={2} dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </ChartBlock>
          </div>
        </CollapsibleSection>

        <CollapsibleSection
          id="mix"
          title="Mix & demand"
          summary="Plans, outcomes, services"
          open={openSections.mix}
          onToggle={() => toggle("mix")}
        >
          <div className="grid gap-5 lg:grid-cols-2">
            <ChartBlock title="Plan distribution">
              {planChart.length === 0 ? (
                <p className="flex h-full items-center justify-center text-xs text-[var(--ink-mute)]">
                  No end users yet
                </p>
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={planChart}
                      dataKey="value"
                      nameKey="name"
                      innerRadius={40}
                      outerRadius={68}
                      paddingAngle={2}
                    >
                      {planChart.map((_, idx) => (
                        <Cell key={idx} fill={PLAN_COLORS[idx % PLAN_COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                  </PieChart>
                </ResponsiveContainer>
              )}
            </ChartBlock>

            <ChartBlock title="Verification outcomes">
              {statusChart.length === 0 ? (
                <p className="flex h-full items-center justify-center text-xs text-[var(--ink-mute)]">
                  No verifications yet
                </p>
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={statusChart}
                      dataKey="value"
                      nameKey="name"
                      innerRadius={40}
                      outerRadius={68}
                      paddingAngle={2}
                    >
                      {statusChart.map((entry, idx) => (
                        <Cell key={idx} fill={entry.fill} />
                      ))}
                    </Pie>
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                  </PieChart>
                </ResponsiveContainer>
              )}
            </ChartBlock>

            <div className="lg:col-span-2">
              <ChartBlock title="Top billed services">
                {servicesChart.length === 0 ? (
                  <p className="flex h-full items-center justify-center text-xs text-[var(--ink-mute)]">
                    No billed service usage yet
                  </p>
                ) : (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={servicesChart} margin={{ top: 4, right: 4, left: -12, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="var(--line)" />
                      <XAxis dataKey="service" tick={{ fontSize: 10 }} stroke="var(--ink-mute)" />
                      <YAxis allowDecimals={false} tick={{ fontSize: 10 }} stroke="var(--ink-mute)" />
                      <Tooltip />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Bar dataKey="events" name="Events" radius={[2, 2, 0, 0]}>
                        {servicesChart.map((_, idx) => (
                          <Cell key={idx} fill={SERVICE_COLORS[idx % SERVICE_COLORS.length]} />
                        ))}
                      </Bar>
                      <Bar dataKey="credits" name="Credits" fill="#0284c8" radius={[2, 2, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </ChartBlock>
            </div>
          </div>
        </CollapsibleSection>

        <CollapsibleSection
          id="quality"
          title="Quality rates"
          summary={`V ${data.valid_rate}% · I ${data.invalid_rate}% · R ${data.risky_rate}% · U ${data.unknown_rate}%`}
          open={openSections.quality}
          onToggle={() => toggle("quality")}
        >
          <KpiGrid cols={4}>
            <KpiTile label="Valid" value={`${data.valid_rate}%`} tone="good" />
            <KpiTile
              label="Invalid"
              value={`${data.invalid_rate}%`}
              tone={data.invalid_rate >= 35 ? "bad" : "neutral"}
            />
            <KpiTile label="Risky" value={`${data.risky_rate}%`} tone="warn" />
            <KpiTile label="Unknown" value={`${data.unknown_rate}%`} tone="accent" />
          </KpiGrid>
        </CollapsibleSection>

        {(data.recent_deletions?.length ?? 0) > 0 ? (
          <CollapsibleSection
            id="archive"
            title="Deleted accounts"
            summary={`${data.recent_deletions.length} recent`}
            open={openSections.archive}
            onToggle={() => toggle("archive")}
          >
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-left text-xs">
                <thead className="border-b border-[var(--line)] text-[10px] uppercase tracking-wide text-[var(--ink-mute)]">
                  <tr>
                    <th className="pb-2 pr-3 font-semibold">Name</th>
                    <th className="pb-2 pr-3 font-semibold">Email</th>
                    <th className="pb-2 pr-3 font-semibold">Deleted</th>
                    <th className="pb-2 pr-3 font-semibold">Verifs</th>
                    <th className="pb-2 pr-3 font-semibold">Spent</th>
                    <th className="pb-2 font-semibold">By</th>
                  </tr>
                </thead>
                <tbody>
                  {data.recent_deletions.map((row) => (
                    <tr key={row.id} className="border-b border-[var(--line)] last:border-0">
                      <td className="py-2 pr-3 font-medium">
                        {row.email ? row.full_name : "Details erased"}
                        {row.email ? (
                          <span className="mt-0.5 block text-[10px] text-[var(--ink-mute)]">
                            @{row.username || "—"}
                          </span>
                        ) : null}
                      </td>
                      <td className="py-2 pr-3 text-[var(--ink-soft)]">{row.email || "—"}</td>
                      <td className="py-2 pr-3 text-[var(--ink-soft)]">
                        {new Date(row.deleted_at).toLocaleDateString()}
                      </td>
                      <td className="py-2 pr-3 tabular-nums">
                        {row.verification_count.toLocaleString()}
                      </td>
                      <td className="py-2 pr-3 tabular-nums">
                        {row.credits_spent.toLocaleString()}
                      </td>
                      <td className="py-2 text-[var(--ink-soft)]">
                        {row.deleted_by_admin_email || "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CollapsibleSection>
        ) : null}
      </div>
    </div>
  );
}
