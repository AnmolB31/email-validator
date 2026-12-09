import { FormEvent, useState } from "react";
import { adminQueryUser, type AdminQueryResponse } from "../../api/auth";
import { LoadingSpinner } from "../../components/LoadingSpinner";
import { Breadcrumbs } from "../../components/Breadcrumbs";

export function AdminQueriesPage() {
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AdminQueryResponse | null>(null);

  async function onSearch(e: FormEvent) {
    e.preventDefault();
    if (!q.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const res = await adminQueryUser(q.trim());
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Query failed");
      setResult(null);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <header className="border-b border-line pb-5">
        <Breadcrumbs fallback="Admin" />
        <h1 className="page-title">Queries</h1>
        <p className="page-subtitle">
          Look up a customer by email or user id — plan, wallet, service grants, and recent credit
          ledger. Aggregate counts only; PII from validations stays encrypted.
        </p>
      </header>

      <form className="flex flex-col gap-3 sm:flex-row" onSubmit={onSearch}>
        <input
          className="flex-1 border border-[var(--line)] bg-[var(--bg)] px-3 py-2 text-sm"
          placeholder="user@example.com or user id"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        <button type="submit" className="btn-primary justify-center" disabled={busy}>
          {busy ? "Searching…" : "Run query"}
        </button>
      </form>

      {error ? <p className="alert alert-error">{error}</p> : null}
      {busy ? <LoadingSpinner label="Querying…" /> : null}

      {result && !result.matched ? (
        <p className="text-sm text-[var(--ink-mute)]">{result.message || "No match"}</p>
      ) : null}

      {result?.matched && result.result ? (
        <div className="space-y-6">
          <section className="grid gap-4 sm:grid-cols-2">
            <div className="card p-5">
              <h2 className="text-sm font-bold uppercase tracking-[0.14em] text-[var(--ink-mute)]">
                Account
              </h2>
              <ul className="mt-3 space-y-1 text-sm text-[var(--ink-soft)]">
                <li>
                  <strong>{result.result.user.full_name}</strong>
                </li>
                <li>{result.result.user.email}</li>
                <li>
                  Role: {result.result.user.role} · Plan: {result.result.user.plan || "free"}
                </li>
                <li>Active: {result.result.user.is_active ? "yes" : "no"}</li>
                <li>Balance: {result.result.balance.toLocaleString()} credits</li>
                <li>
                  Verifications: {result.result.verification_count} · Bulk jobs:{" "}
                  {result.result.bulk_job_count}
                </li>
              </ul>
            </div>
            <div className="card p-5">
              <h2 className="text-sm font-bold uppercase tracking-[0.14em] text-[var(--ink-mute)]">
                Service grants
              </h2>
              <ul className="mt-3 max-h-48 space-y-1 overflow-y-auto text-sm">
                {Object.entries(result.result.grants).map(([key, on]) => (
                  <li key={key} className="flex justify-between border-b border-[var(--line)] py-1">
                    <span>{key}</span>
                    <span className={on ? "text-[var(--ok)]" : "text-[var(--ink-mute)]"}>
                      {on ? "enabled" : "off"}
                    </span>
                  </li>
                ))}
                {Object.keys(result.result.grants).length === 0 ? (
                  <li className="text-[var(--ink-mute)]">Provider account — no product grants</li>
                ) : null}
              </ul>
            </div>
          </section>

          <section className="card">
            <div className="border-b border-[var(--line)] px-5 py-3">
              <h2 className="text-sm font-bold uppercase tracking-[0.14em] text-[var(--ink-mute)]">
                Recent ledger
              </h2>
            </div>
            {result.result.recent_ledger.length === 0 ? (
              <p className="p-5 text-sm text-[var(--ink-mute)]">No ledger rows</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[520px] text-left text-sm">
                  <thead className="border-b border-[var(--line)] text-xs uppercase tracking-wide text-[var(--ink-mute)]">
                    <tr>
                      <th className="px-5 py-3">When</th>
                      <th className="px-3 py-3">Delta</th>
                      <th className="px-3 py-3">Balance</th>
                      <th className="px-3 py-3">Reason</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.result.recent_ledger.map((row) => (
                      <tr key={row.id} className="border-b border-[var(--line)] last:border-0">
                        <td className="px-5 py-3 text-[var(--ink-soft)]">
                          {new Date(row.created_at).toLocaleString()}
                        </td>
                        <td
                          className={`px-3 py-3 font-semibold ${
                            row.delta < 0 ? "text-[var(--bad)]" : "text-[var(--ok)]"
                          }`}
                        >
                          {row.delta > 0 ? `+${row.delta}` : row.delta}
                        </td>
                        <td className="px-3 py-3">{row.balance_after}</td>
                        <td className="px-3 py-3 text-[var(--ink-soft)]">{row.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      ) : null}
    </div>
  );
}
