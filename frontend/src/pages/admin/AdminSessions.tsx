import { useEffect, useState } from "react";
import {
  fetchAdminSessions,
  revokeAdminSession,
  type AdminSession,
} from "../../api/auth";
import { LoadingSpinner } from "../../components/LoadingSpinner";

export function AdminSessionsPage() {
  const [items, setItems] = useState<AdminSession[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchAdminSessions(true);
      setItems(data.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load sessions");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function onRevoke(session: AdminSession) {
    setMessage(null);
    setError(null);
    try {
      await revokeAdminSession(session.id);
      setMessage(`Revoked session for ${session.user_email}`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Revoke failed");
    }
  }

  return (
    <div className="space-y-6">
      <header className="border-b border-line pb-5">
        <p className="text-[11px] font-bold uppercase tracking-[0.22em] text-[var(--accent-dark)]">
          Admin
        </p>
        <h1 className="page-title">Active sessions</h1>
        <p className="page-subtitle">
          Each login creates an isolated session. Revoking ends that session without affecting
          other users.
        </p>
      </header>

      {error ? <p className="alert alert-error">{error}</p> : null}
      {message ? <p className="text-sm text-[var(--ok)]">{message}</p> : null}

      <section className="card">
        {loading ? (
          <div className="p-8">
            <LoadingSpinner label="Loading sessions…" />
          </div>
        ) : items.length === 0 ? (
          <p className="p-6 text-sm text-[var(--ink-mute)]">No active sessions.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-left text-sm">
              <thead className="border-b border-[var(--line)] text-xs uppercase tracking-wide text-[var(--ink-mute)]">
                <tr>
                  <th className="px-5 py-3 font-semibold">User</th>
                  <th className="px-4 py-3 font-semibold">Role</th>
                  <th className="px-4 py-3 font-semibold">Started</th>
                  <th className="px-4 py-3 font-semibold">IP</th>
                  <th className="px-4 py-3 font-semibold">Action</th>
                </tr>
              </thead>
              <tbody>
                {items.map((s) => (
                  <tr key={s.id} className="border-b border-[var(--line)] last:border-0">
                    <td className="px-5 py-3 font-medium">{s.user_email}</td>
                    <td className="px-4 py-3 uppercase tracking-wide text-[var(--ink-mute)]">
                      {s.user_role}
                    </td>
                    <td className="px-4 py-3 text-[var(--ink-soft)]">
                      {new Date(s.created_at).toLocaleString()}
                    </td>
                    <td className="px-4 py-3 text-[var(--ink-soft)]">{s.ip_address || "—"}</td>
                    <td className="px-4 py-3">
                      <button
                        type="button"
                        className="text-xs font-semibold text-[var(--bad)] underline"
                        onClick={() => void onRevoke(s)}
                      >
                        Revoke
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
