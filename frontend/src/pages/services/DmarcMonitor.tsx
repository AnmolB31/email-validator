import { FormEvent, useState } from "react";
import { DmarcResponse, runDmarcCheck } from "../../api/services";
import { KpiGrid, KpiTile } from "../../components/KpiTile";
import { LoadingSpinner } from "../../components/LoadingSpinner";
import { ServiceShell } from "../../components/ServiceShell";

export function DmarcMonitor() {
  const [domain, setDomain] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<DmarcResponse | null>(null);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!domain.trim() || loading) return;
    setLoading(true);
    setError(null);
    try {
      setResult(await runDmarcCheck(domain.trim()));
    } catch (err) {
      setResult(null);
      setError(err instanceof Error ? err.message : "DMARC check failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <ServiceShell
      title="DMARC Monitor"
      subtitle="Fetch and interpret the domain DMARC policy so you can spot weak or missing authentication coverage."
    >
      <form onSubmit={onSubmit} className="card p-5 sm:p-6">
        <label className="text-sm font-semibold text-ink">Domain</label>
        <div className="mt-2 flex flex-col gap-3 sm:flex-row">
          <input className="input" value={domain} onChange={(e) => setDomain(e.target.value)} placeholder="example.com" />
          <button className="btn-primary sm:min-w-[140px]" disabled={loading || !domain.trim()}>
            {loading ? "Checking..." : "Check DMARC"}
          </button>
        </div>
        {loading ? <div className="mt-4"><LoadingSpinner /></div> : null}
        {error ? <p className="mt-4 rounded-lg bg-bad-soft px-4 py-3 text-sm text-bad">{error}</p> : null}
      </form>

      {result ? (
        <div className="space-y-4">
          <div className="card p-5">
            <div className="flex flex-wrap items-center gap-3">
              <p className="font-display text-xl font-semibold text-ink">{result.domain}</p>
              <span
                className={`rounded-full px-2.5 py-1 text-xs font-semibold ring-1 ${
                  result.present
                    ? "bg-ok-soft text-ok ring-ok-soft"
                    : "bg-bad-soft text-bad ring-bad-soft"
                }`}
              >
                {result.present ? "DMARC present" : "DMARC missing"}
              </span>
            </div>
            <div className="mt-4">
              <KpiGrid cols={4}>
                {["p", "sp", "pct", "rua"].map((key) => (
                  <KpiTile
                    key={key}
                    label={key}
                    value={result.policy?.[key] || "—"}
                  />
                ))}
              </KpiGrid>
            </div>
          </div>

          <div className="card p-4">
            <p className="text-sm font-semibold text-ink">Raw record</p>
            <pre className="mt-2 whitespace-pre-wrap break-all rounded-lg bg-code p-4 text-xs text-code-fg">
              {result.records.join("\n") || "No DMARC TXT record found at _dmarc." + result.domain}
            </pre>
          </div>

          <div className="card p-4">
            <p className="text-sm font-semibold text-ink">Recommendations</p>
            <ul className="mt-2 space-y-2 text-sm text-ink-soft">
              {result.recommendations.map((r) => (
                <li key={r} className="rounded-lg bg-surface-soft px-3 py-2">• {r}</li>
              ))}
            </ul>
          </div>
        </div>
      ) : null}
    </ServiceShell>
  );
}
