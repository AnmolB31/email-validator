import { FormEvent, useEffect, useState } from "react";
import {
  createUser,
  listUsers,
  type AuthUser,
  type UserRole,
} from "../api/auth";
import { AdminUserManageModal } from "../components/AdminUserManageModal";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { Modal } from "../components/Modal";

export function AdminUsers() {
  const [items, setItems] = useState<AuthUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const [createOpen, setCreateOpen] = useState(false);
  const [fullName, setFullName] = useState("");
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<UserRole>("user");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  const [manageUser, setManageUser] = useState<AuthUser | null>(null);

  async function load(options?: { clearMissingManage?: boolean }) {
    setLoading(true);
    setError(null);
    try {
      const data = await listUsers();
      setItems(data.items);
      if (manageUser) {
        const refreshed = data.items.find((u) => u.id === manageUser.id);
        if (refreshed) setManageUser(refreshed);
        else if (options?.clearMissingManage) setManageUser(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load users");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function openCreateModal() {
    setCreateError(null);
    setCreateOpen(true);
  }

  function closeCreateModal() {
    if (creating) return;
    setCreateOpen(false);
    setCreateError(null);
  }

  function resetCreateForm() {
    setFullName("");
    setUsername("");
    setEmail("");
    setPassword("");
    setRole("user");
    setCreateError(null);
  }

  async function onCreate(e: FormEvent) {
    e.preventDefault();
    setCreating(true);
    setCreateError(null);
    setMessage(null);
    try {
      await createUser({
        email: email.trim(),
        username: username.trim(),
        password,
        full_name: fullName.trim(),
        role,
      });
      resetCreateForm();
      setCreateOpen(false);
      setMessage("User created");
      await load();
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : "Create failed");
    } finally {
      setCreating(false);
    }
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-4 border-b border-line pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0">
          <p className="page-eyebrow">Admin</p>
          <h1 className="page-title">Users</h1>
          <p className="page-subtitle">
            Open a customer to assign plans, grant credits, enable services, or permanently delete
            the account (archived for analytics).
          </p>
        </div>
        <button type="button" className="btn-primary shrink-0" onClick={openCreateModal}>
          Create user
        </button>
      </header>

      {error ? (
        <div className="alert alert-error">
          {error}
        </div>
      ) : null}
      {message ? (
        <div className="alert alert-success">
          {message}
        </div>
      ) : null}

      <section className="overflow-hidden card">
        <div className="flex items-center justify-between gap-3 border-b border-[var(--line)] px-5 py-3.5">
          <h2 className="section-title">All users</h2>
          <p className="text-xs tabular-nums text-[var(--ink-mute)]">
            {loading ? "…" : `${items.length} account${items.length === 1 ? "" : "s"}`}
          </p>
        </div>
        {loading ? (
          <div className="p-8">
            <LoadingSpinner label="Loading users…" />
          </div>
        ) : items.length === 0 ? (
          <div className="px-5 py-10 text-sm text-[var(--ink-mute)]">No users yet.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] table-fixed text-left text-sm">
              <colgroup>
                <col className="w-[22%]" />
                <col className="w-[16%]" />
                <col className="w-[26%]" />
                <col className="w-[10%]" />
                <col className="w-[10%]" />
                <col className="w-[10%]" />
                <col className="w-[12%]" />
              </colgroup>
              <thead className="border-b border-[var(--line)] text-[10px] uppercase tracking-[0.12em] text-[var(--ink-mute)]">
                <tr>
                  <th className="px-5 py-3 font-semibold">Name</th>
                  <th className="px-3 py-3 font-semibold">Username</th>
                  <th className="px-3 py-3 font-semibold">Email</th>
                  <th className="px-3 py-3 font-semibold">Plan</th>
                  <th className="px-3 py-3 font-semibold">Role</th>
                  <th className="px-3 py-3 font-semibold">Status</th>
                  <th className="px-3 py-3 pr-5 text-right font-semibold">Actions</th>
                </tr>
              </thead>
              <tbody>
                {items.map((u) => (
                  <tr
                    key={u.id}
                    className="border-b border-[var(--line)] last:border-0 hover:bg-[var(--bg-soft)]"
                  >
                    <td className="truncate px-5 py-3 font-medium">{u.full_name}</td>
                    <td className="truncate px-3 py-3 text-[var(--ink-soft)]">
                      {u.username || "—"}
                    </td>
                    <td className="truncate px-3 py-3 text-[var(--ink-soft)]">{u.email}</td>
                    <td className="truncate px-3 py-3 capitalize">{u.plan || "free"}</td>
                    <td className="truncate px-3 py-3 capitalize">{u.role}</td>
                    <td className="px-3 py-3">
                      <span className={u.is_active ? "text-[var(--ok)]" : "text-[var(--bad)]"}>
                        {u.is_active ? "active" : "disabled"}
                      </span>
                    </td>
                    <td className="px-3 py-3 pr-5 text-right">
                      <button
                        type="button"
                        className="btn-secondary px-3 py-1.5 text-xs"
                        onClick={() => setManageUser(u)}
                      >
                        Manage
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {manageUser ? (
        <AdminUserManageModal
          user={manageUser}
          onClose={() => setManageUser(null)}
          onUpdated={() => load()}
          onDeleted={async () => {
            setMessage(`Deleted ${manageUser.email} — archive retained in analytics`);
            setManageUser(null);
            await load({ clearMissingManage: true });
          }}
        />
      ) : null}

      <Modal
        open={createOpen}
        title="Create user"
        subtitle="Add a customer or provider account"
        onClose={closeCreateModal}
        closeDisabled={creating}
        size="md"
        footer={
          <div className="flex justify-end gap-2">
            <button
              type="button"
              className="btn-secondary"
              onClick={closeCreateModal}
              disabled={creating}
            >
              Cancel
            </button>
            <button type="submit" form="create-user-form" className="btn-primary" disabled={creating}>
              {creating ? "Creating…" : "Create user"}
            </button>
          </div>
        }
      >
        <form id="create-user-form" className="grid gap-4 sm:grid-cols-2" onSubmit={onCreate}>
          <label className="block space-y-1.5 sm:col-span-2">
            <span className="field-label">Full name</span>
            <input
              className="input"
              placeholder="Full name"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              required
              minLength={2}
              maxLength={120}
              autoFocus
            />
          </label>
          <label className="block space-y-1.5">
            <span className="field-label">Username</span>
            <input
              className="input"
              placeholder="Unique username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              required
              minLength={3}
              maxLength={30}
              pattern="[A-Za-z][A-Za-z0-9._\-]{2,29}"
              title="3–30 chars; start with a letter; letters, numbers, . _ - only"
            />
          </label>
          <label className="block space-y-1.5">
            <span className="field-label">Role</span>
            <select
              className="input"
              value={role}
              onChange={(e) => setRole(e.target.value as UserRole)}
            >
              <option value="user">User (customer)</option>
              <option value="admin">Admin (provider)</option>
            </select>
          </label>
          <label className="block space-y-1.5 sm:col-span-2">
            <span className="field-label">Email</span>
            <input
              className="input"
              placeholder="Email"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </label>
          <label className="block space-y-1.5 sm:col-span-2">
            <span className="field-label">Password</span>
            <input
              className="input"
              placeholder="Strong password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={8}
              maxLength={128}
            />
            <span className="field-hint">
              8+ chars with upper, lower, number, and special character.
            </span>
          </label>
          {createError ? (
            <p className="sm:col-span-2 text-sm text-[var(--bad)]">{createError}</p>
          ) : null}
        </form>
      </Modal>
    </div>
  );
}
