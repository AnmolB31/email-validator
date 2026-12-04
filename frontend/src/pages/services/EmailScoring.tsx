import { FormEvent, useState } from "react";
import { verifyForScoring } from "../../api/services";
import { LoadingSpinner } from "../../components/LoadingSpinner";
import { ScoreMeter } from "../../components/ScoreMeter";
import { ServiceShell } from "../../components/ServiceShell";
import { StatusBadge } from "../../components/StatusBadge";
import type { VerifyResponse } from "../../types";

export function EmailScoring() {
  const [email, setEmail] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<VerifyResponse | null>(null);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!email.trim() || loading) return;
    setLoading(true);
    setError(null);
    try {
      setResult(await verifyForScoring(email.trim()));
    } catch (err) {
      setResult(null);
      setError(err instanceof Error ? err.message : "Scoring failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <ServiceShell
      title="Email Scoring"
      subtitle="Deterministic multi-signal quality score with every deduction explained — not a black-box AI grade."
    >
      <form onSubmit={onSubmit} className="card p-5 sm:p-6">
        <label className="text-sm font-semibold text-ink">Email address</label>
        <div className="mt-2 flex flex-col gap-3 sm:flex-row">
          <input
            className="input"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="name@company.com"
            disabled={loading}
          />
          <button className="btn-primary sm:min-w-[140px]" disabled={loading || !email.trim()}>
            {loading ? "Scoring..." : "Score email"}
          </button>
        </div>
        {loading ? <div className="mt-4"><LoadingSpinner label="Computing explainable score..." /></div> : null}
        {error ? <p className="mt-4 rounded-lg bg-bad-soft px-4 py-3 text-sm text-bad">{error}</p> : null}
      </form>

      {result ? (
        <div className="card space-y-5 p-5 sm:p-6">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="break-all font-display text-xl font-semibold text-ink">{result.email}</p>
              <div className="mt-2 flex items-center gap-2">
                <StatusBadge status={result.status} />
                <span className="text-xs font-semibold uppercase tracking-wide text-ink-mute">
                  Risk {result.risk}
                </span>
              </div>
            </div>
            <ScoreMeter score={result.score} />
          </div>
          <div className="rounded-lg bg-surface-soft p-4">
            <p className="text-sm font-semibold text-ink">Score breakdown</p>
            <ul className="mt-2 space-y-1.5 text-sm text-ink-soft">
              {result.score_reasons.map((r) => (
                <li key={r}>• {r}</li>
              ))}
            </ul>
          </div>
        </div>
      ) : null}
    </ServiceShell>
  );
}
