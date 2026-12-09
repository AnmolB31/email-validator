import { useEffect, useState } from "react";
import {
  fetchAdminOverview,
  fetchAdminSessions,
  fetchSmtpReadiness,
  revokeAdminSession,
  type AdminOverview,
  type AdminSession,
  type SmtpReadiness,
} from "../../api/auth";
import { KpiGrid, KpiTile } from "../../components/KpiTile";
import { LoadingSpinner } from "../../components/LoadingSpinner";
import { Breadcrumbs } from "../../components/Breadcrumbs";

/** Whether verification results can be mailbox-level, or only syntax/DNS/MX. */
function MailboxCheckReadiness() {
  const [result, setResult] = useState<SmtpReadiness | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      setResult(await fetchSmtpReadiness());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Check failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-labelledby="readiness-title">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--line)] px-5 py-3">
        <div>
          <h2 id="readiness-title" className="text-sm font-bold uppercase tracking-[0.14em] text-[var(--ink-mute)]">
            Mailbox checks
          </h2>
          <p className="mt-0.5 text-xs text-[var(--ink-mute)]">
            Can this server ask mail servers whether a mailbox exists? Without it, results rely on syntax, DNS and MX only.
          </p>
        </div>
        <button type="button" className="btn-secondary" onClick={() => void run()} disabled={busy}>
          {busy ? "Checking…" : result ? "Check again" : "Run check"}
        </button>
      </div>
      {error ? <p className="alert alert-error m-5">{error}</p> : null}
      {result ? (
        <div className="space-y-3 p-5">
          <p className={result.ready ? "alert alert-success" : "alert alert-warning"}>
            {result.ready
              ? "Ready: results can confirm or reject individual mailboxes."
              : "Not ready: fix the items below, or closed mailboxes on working domains will not be detected."}
          </p>
          <ul className="space-y-2 text-sm">
            {result.checks.map((c) => (
              <li key={c.id} className="flex gap-3">
                <span aria-hidden className={`shrink-0 font-bold ${c.ok ? "text-[var(--ok)]" : "text-[var(--bad)]"}`}>
                  {c.ok ? "✓" : "✗"}
                </span>
                <span>
                  <span className="font-semibold">{c.label}</span>
                  <span className="block break-words text-xs text-[var(--ink-mute)]">{c.detail}</span>
                </span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}

export function AdminMonitoringPage() {
  const [data, setData] = useState<AdminOverview | null>(null);
  const [sessions, setSessions] = useState<AdminSession[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    try {
      const [overview, sess] = await Promise.all([
        fetchAdminOverview(),
        fetchAdminSessions(true),
      ]);
      setData(overview);
      setSessions(sess.items);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load monitoring");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function onRevoke(id: string) {
    setBusyId(id);
    try {
      await revokeAdminSession(id);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Revoke failed");
    } finally {
      setBusyId(null);
    }
  }

  if (loading) {
    return (
      <LoadingSpinner page label="Loading monitoring…" />
    );
  }

  if (error && !data) {
    return <p className="alert alert-error">{error}</p>;
  }

  const cards = data
    ? [
        { label: "Total users", value: data.total_users },
        { label: "Active users", value: data.active_users },
        { label: "Live sessions", value: data.active_sessions },
        { label: "Verifications", value: data.total_verifications },
        { label: "Bulk jobs", value: data.total_bulk_jobs },
        { label: "Disabled", value: data.disabled_users },
      ]
    : [];

  return (
    <div className="space-y-6">
      <header className="border-b border-line pb-5">
        <Breadcrumbs fallback="Admin" />
        <h1 className="page-title">Monitoring</h1>
        <p className="page-subtitle">
          Aggregate usage and active sessions. Manage access from Users — you do not run product
          tools from this console.
        </p>
      </header>

      {error ? <p className="alert alert-error">{error}</p> : null}

      <KpiGrid cols={3}>
        {cards.map((card) => (
          <KpiTile key={card.label} label={card.label} value={card.value.toLocaleString()} />
        ))}
      </KpiGrid>

      <MailboxCheckReadiness />

      <section className="card">
        <div className="border-b border-[var(--line)] px-5 py-3">
          <h2 className="text-sm font-bold uppercase tracking-[0.14em] text-[var(--ink-mute)]">
            Active sessions
          </h2>
        </div>
        {sessions.length === 0 ? (
          <p className="p-5 text-sm text-[var(--ink-mute)]">No active sessions.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-sm">
              <thead className="border-b border-[var(--line)] text-xs uppercase tracking-wide text-[var(--ink-mute)]">
                <tr>
                  <th className="px-5 py-3">User</th>
                  <th className="px-3 py-3">Role</th>
                  <th className="px-3 py-3">Started</th>
                  <th className="px-3 py-3">Location / IP</th>
                  <th className="px-3 py-3" />
                </tr>
              </thead>
              <tbody>
                {sessions.map((s) => (
                  <tr key={s.id} className="border-b border-[var(--line)] last:border-0">
                    <td className="px-5 py-3">{s.user_email}</td>
                    <td className="px-3 py-3 capitalize">{s.user_role}</td>
                    <td className="px-3 py-3 text-[var(--ink-soft)]">
                      {new Date(s.created_at).toLocaleString()}
                    </td>
                    <td className="px-3 py-3">
                      {s.location ? <span className="block text-[var(--ink)]">{s.location}</span> : null}
                      <span className="font-mono text-xs text-[var(--ink-mute)]">{s.ip_address || "—"}</span>
                    </td>
                    <td className="px-3 py-3 text-right">
                      <button
                        type="button"
                        className="text-xs font-semibold text-[var(--bad)]"
                        disabled={busyId === s.id}
                        onClick={() => void onRevoke(s.id)}
                      >
                        Revoke
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="border-t border-[var(--line)] px-5 py-2 text-right text-[11px] text-[var(--ink-mute)]">
              <a href="https://db-ip.com" target="_blank" rel="noreferrer" className="hover:underline">
                IP Geolocation by DB-IP
              </a>
            </p>
          </div>
        )}
      </section>
    </div>
  );
}
