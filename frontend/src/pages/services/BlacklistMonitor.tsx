import { FormEvent, useState } from "react";
import { BlacklistResponse, runBlacklistCheck } from "../../api/services";
import { KpiGrid, KpiTile } from "../../components/KpiTile";
import { LoadingSpinner } from "../../components/LoadingSpinner";
import { ServiceShell } from "../../components/ServiceShell";

export function BlacklistMonitor() {
  const [target, setTarget] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<BlacklistResponse | null>(null);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!target.trim() || loading) return;
    setLoading(true);
    setError(null);
    try {
      setResult(await runBlacklistCheck(target.trim()));
    } catch (err) {
      setResult(null);
      setError(err instanceof Error ? err.message : "Blacklist check failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <ServiceShell
      title="Blacklist Monitoring"
      subtitle="Best-effort DNSBL lookups for a domain or IPv4 address. Some lists rate-limit residential networks — inconclusive results are reported honestly."
    >
      <form onSubmit={onSubmit} className="card p-5 sm:p-6">
        <label className="text-sm font-semibold text-ink">Domain or IPv4</label>
        <div className="mt-2 flex flex-col gap-3 sm:flex-row">
          <input
            className="input"
            value={target}
            onChange={(e) => setTarget(e.target.value)}
            placeholder="example.com or 203.0.113.10"
          />
          <button className="btn-primary sm:min-w-[150px]" disabled={loading || !target.trim()}>
            {loading ? "Checking..." : "Check blacklists"}
          </button>
        </div>
        {loading ? <div className="mt-4"><LoadingSpinner label="Querying DNSBLs..." /></div> : null}
        {error ? <p className="mt-4 rounded-lg bg-bad-soft px-4 py-3 text-sm text-bad">{error}</p> : null}
      </form>

      {result ? (
        <div className="space-y-4">
          <div className="card p-5">
            <p className="font-display text-xl font-semibold text-ink">{result.summary}</p>
            <p className="mt-2 text-sm text-ink-mute">
              Target {result.target}
              {result.ip ? ` · IP ${result.ip}` : ""}
              {result.resolved_from ? ` (resolved from ${result.resolved_from})` : ""}
            </p>
            <div className="mt-4">
              <KpiGrid cols={3}>
                <KpiTile label="Listed" value={result.listed_count} tone="bad" />
                <KpiTile label="Clean" value={result.clean.length} tone="good" />
                <KpiTile label="Unknown" value={result.unknown.length} />
              </KpiGrid>
            </div>
          </div>

          {result.listed.length ? (
            <div className="card border-bad p-4">
              <p className="font-semibold text-bad">Listings</p>
              <ul className="mt-2 space-y-1 text-sm text-bad">
                {result.listed.map((l) => (
                  <li key={l.zone}>{l.zone} · {l.codes}</li>
                ))}
              </ul>
            </div>
          ) : null}

          <div className="grid gap-4 md:grid-cols-2">
            <div className="card p-4">
              <p className="text-sm font-semibold text-ink">Clean</p>
              <ul className="mt-2 space-y-1 text-sm text-ink-soft">
                {result.clean.map((z) => <li key={z}>{z}</li>)}
                {!result.clean.length ? <li className="text-ink-mute">None</li> : null}
              </ul>
            </div>
            <div className="card p-4">
              <p className="text-sm font-semibold text-ink">Inconclusive</p>
              <ul className="mt-2 space-y-1 text-sm text-ink-soft">
                {result.unknown.map((z) => <li key={z}>{z}</li>)}
                {!result.unknown.length ? <li className="text-ink-mute">None</li> : null}
              </ul>
            </div>
          </div>
        </div>
      ) : null}
    </ServiceShell>
  );
}

