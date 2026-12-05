import { FormEvent, useState } from "react";
import { FinderResponse, runEmailFinder } from "../../api/services";
import { LoadingSpinner } from "../../components/LoadingSpinner";
import { ServiceShell } from "../../components/ServiceShell";
import { StatusBadge } from "../../components/StatusBadge";
import { useCredits } from "../../credits/CreditsContext";

export function EmailFinder() {
  const { refresh } = useCredits();
  const [first, setFirst] = useState("");
  const [last, setLast] = useState("");
  const [domain, setDomain] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<FinderResponse | null>(null);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (loading) return;
    setLoading(true);
    setError(null);
    try {
      setResult(
        await runEmailFinder({
          first_name: first.trim(),
          last_name: last.trim(),
          domain: domain.trim(),
        })
      );
    } catch (err) {
      setResult(null);
      setError(err instanceof Error ? err.message : "Finder failed");
    } finally {
      setLoading(false);
      void refresh();
    }
  }

  return (
    <ServiceShell
      title="Email Finder"
      subtitle="Generates the most common company email patterns and checks each one with the mail server. Confirmed addresses are listed first."
    >
      <form onSubmit={onSubmit} className="card grid gap-4 p-5 sm:grid-cols-3 sm:p-6">
        <div>
          <label className="text-sm font-semibold text-ink">First name</label>
          <input className="input mt-1" value={first} onChange={(e) => setFirst(e.target.value)} placeholder="Jane" />
        </div>
        <div>
          <label className="text-sm font-semibold text-ink">Last name</label>
          <input className="input mt-1" value={last} onChange={(e) => setLast(e.target.value)} placeholder="Doe" />
        </div>
        <div>
          <label className="text-sm font-semibold text-ink">Domain</label>
          <input className="input mt-1" value={domain} onChange={(e) => setDomain(e.target.value)} placeholder="acme.com" />
        </div>
        <div className="sm:col-span-3">
          <button className="btn-primary" disabled={loading || !first || !last || !domain}>
            {loading ? "Finding..." : "Find candidates"}
          </button>
        </div>
        {loading ? <div className="sm:col-span-3"><LoadingSpinner label="Generating and scoring patterns..." /></div> : null}
        {error ? <p className="sm:col-span-3 rounded-lg bg-bad-soft px-4 py-3 text-sm text-bad">{error}</p> : null}
      </form>

      {result ? (
        <div className="card overflow-hidden">
          <div className="border-b border-line px-5 py-4">
            <p className="font-semibold text-ink">Candidates for @{result.domain}</p>
            {result.best_guess ? (
              <p className="mt-2 text-sm text-ink">
                {result.confirmed_count ? "Confirmed: " : "Best guess: "}
                <span className="font-semibold">{result.best_guess}</span>
              </p>
            ) : null}
            <p className="mt-1 text-sm text-ink-mute">{result.note}</p>
          </div>
          <div className="overflow-x-auto">
            <table className="min-w-full text-left text-sm">
              <thead className="bg-surface-soft text-xs uppercase tracking-wide text-ink-mute">
                <tr>
                  <th className="px-5 py-3">Email</th>
                  <th className="px-5 py-3">Pattern</th>
                  <th className="px-5 py-3">Status</th>
                  <th className="px-5 py-3">Mail server</th>
                  <th className="px-5 py-3">Score</th>
                </tr>
              </thead>
              <tbody>
                {result.candidates.map((c) => (
                  <tr key={c.email} className="border-t border-line">
                    <td className="px-5 py-3 font-medium text-ink">{c.email}</td>
                    <td className="px-5 py-3 text-ink-mute">{c.pattern}</td>
                    <td className="px-5 py-3"><StatusBadge status={c.status} /></td>
                    <td className="px-5 py-3 text-ink-soft">
                      {c.confirmed ? (
                        <span className="font-semibold text-ok">Confirmed</span>
                      ) : c.smtp_status === "rejected" ? (
                        <span className="text-bad">Rejected</span>
                      ) : (
                        <span className="text-ink-mute">Not confirmed</span>
                      )}
                    </td>
                    <td className="px-5 py-3">{c.score}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}
    </ServiceShell>
  );
}
