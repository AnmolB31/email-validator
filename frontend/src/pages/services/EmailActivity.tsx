import { FormEvent, useState } from "react";
import { ActivityResponse, runActivityEstimate } from "../../api/services";
import { KpiGrid, KpiTile } from "../../components/KpiTile";
import { LoadingSpinner } from "../../components/LoadingSpinner";
import { ServiceShell } from "../../components/ServiceShell";
import { StatusBadge } from "../../components/StatusBadge";

export function EmailActivity() {
  const [email, setEmail] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ActivityResponse | null>(null);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!email.trim() || loading) return;
    setLoading(true);
    setError(null);
    try {
      setResult(await runActivityEstimate(email.trim()));
    } catch (err) {
      setResult(null);
      setError(err instanceof Error ? err.message : "Activity estimate failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <ServiceShell
      title="Email Activity"
      subtitle="Engagement score from ESP telemetry (opens/clicks/replies) when available, blended with mailbox-quality signals."
    >
      <form onSubmit={onSubmit} className="card p-5 sm:p-6">
        <label className="text-sm font-semibold text-ink">Email address</label>
        <div className="mt-2 flex flex-col gap-3 sm:flex-row">
          <input
            className="input"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="user@company.com"
          />
          <button className="btn-primary sm:min-w-[160px]" disabled={loading || !email.trim()}>
            {loading ? "Analyzing..." : "Estimate activity"}
          </button>
        </div>
        {loading ? (
          <div className="mt-4">
            <LoadingSpinner />
          </div>
        ) : null}
        {error ? (
          <p className="mt-4 alert alert-error">
            {error}
          </p>
        ) : null}
      </form>

      {result ? (
        <div className="card space-y-4 p-5 sm:p-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="font-display text-xl font-semibold text-ink">{result.email}</p>
              <div className="mt-2 flex flex-wrap gap-2">
                <StatusBadge status={result.band} />
                <span className="text-sm text-ink-mute">
                  Provider: {result.provider || result.method || "heuristic"} · Validation:{" "}
                  {result.validation_status} ({result.validation_score})
                </span>
              </div>
            </div>
            <KpiTile
              label="Activity score"
              value={result.activity_score}
              tone="accent"
              className="w-auto min-w-[8.5rem]"
            />
          </div>

          {result.telemetry ? (
            <KpiGrid cols={4}>
              <KpiTile label="Opens" value={result.telemetry.opens} />
              <KpiTile label="Clicks" value={result.telemetry.clicks} />
              <KpiTile label="Replies" value={result.telemetry.replies} />
              <KpiTile
                label="Last seen"
                value={
                  result.telemetry.last_engagement_at
                    ? result.telemetry.last_engagement_at.slice(0, 10)
                    : "—"
                }
              />
            </KpiGrid>
          ) : null}

          {result.recommendation ? (
            <p className="rounded-lg border border-[var(--line)] bg-[var(--bg-soft)] px-4 py-3 text-sm text-[var(--ink-soft)]">
              {result.recommendation}
            </p>
          ) : null}

          <div>
            <p className="text-xs font-bold uppercase tracking-[0.14em] text-[var(--ink-mute)]">
              Signals used
            </p>
            <ul className="mt-2 space-y-2 text-sm text-ink-soft">
              {result.signals.map((s) => (
                <li key={s} className="rounded-lg bg-surface-soft px-4 py-2">
                  • {s}
                </li>
              ))}
            </ul>
          </div>

          <p className="text-xs leading-relaxed text-ink-mute">{result.disclaimer}</p>
        </div>
      ) : null}
    </ServiceShell>
  );
}
