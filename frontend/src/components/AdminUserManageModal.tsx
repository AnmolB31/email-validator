import { FormEvent, useEffect, useState } from "react";
import {
  adminQueryUser,
  adminResetMfa,
  deleteUser,
  fetchUserServices,
  updateUser,
  updateUserServices,
  type AuthUser,
  type ServiceCatalogItem,
  type UserRole,
} from "../api/auth";
import {
  adminAssignPlan,
  adminGrantCredits,
  adminGrantPack,
  fetchCreditsMe,
  type CreditPack,
  type PlanId,
  type PlanInfo,
} from "../api/credits";
import { useCurrency } from "../currency/CurrencyContext";
import { ConfirmDialog } from "./ConfirmDialog";
import { CurrencySelect } from "./CurrencySelect";
import { KpiGrid, KpiTile } from "./KpiTile";
import { LoadingSpinner } from "./LoadingSpinner";
import { Modal } from "./Modal";
import { PasswordInput } from "./PasswordInput";

type Tab = "access" | "plan" | "services" | "danger";

type Props = {
  user: AuthUser;
  onClose: () => void;
  onUpdated: () => Promise<void> | void;
  onDeleted?: () => Promise<void> | void;
};

export function AdminUserManageModal({ user, onClose, onUpdated, onDeleted }: Props) {
  const { formatFromUsd } = useCurrency();
  const [tab, setTab] = useState<Tab>(user.role === "user" ? "services" : "access");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const [balance, setBalance] = useState<number | null>(null);
  const [plan, setPlan] = useState<string>(user.plan || "free");
  const [isActive, setIsActive] = useState(user.is_active);
  const [role, setRole] = useState<UserRole>(user.role);
  const [username, setUsername] = useState(user.username || "");
  const [fullName, setFullName] = useState(user.full_name || "");
  const [password, setPassword] = useState("");
  const [resetMfaOpen, setResetMfaOpen] = useState(false);
  const [deleteReason, setDeleteReason] = useState("");
  const [deleteConfirm, setDeleteConfirm] = useState("");
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const [plans, setPlans] = useState<PlanInfo[]>([]);
  const [packs, setPacks] = useState<CreditPack[]>([]);
  const [planId, setPlanId] = useState<PlanId>((user.plan as PlanId) || "starter");
  const [grantOnAssign, setGrantOnAssign] = useState(true);
  const [billing, setBilling] = useState<"monthly" | "annual">("monthly");
  const [packId, setPackId] = useState("topup_1500");
  const [amount, setAmount] = useState("100");
  const [note, setNote] = useState("Admin top-up");

  const [grants, setGrants] = useState<Record<string, boolean>>({});
  const [catalog, setCatalog] = useState<ServiceCatalogItem[]>([]);

  useEffect(() => {
    setUsername(user.username || "");
    setFullName(user.full_name || "");
    setIsActive(user.is_active);
    setRole(user.role);
    setPassword("");
    setDeleteReason("");
    setDeleteConfirm("");
    setConfirmOpen(false);
    setError(null);
    setMessage(null);
  }, [user]);

  useEffect(() => {
    let active = true;
    (async () => {
      setLoading(true);
      setError(null);
      const failures: string[] = [];
      try {
        const me = await fetchCreditsMe();
        if (!active) return;
        setPlans(me.plans);
        setPacks(me.packs);
        const popularPack = me.packs.find((p) => p.popular) ?? me.packs[0];
        if (popularPack) setPackId(popularPack.id);
        if (user.plan) setPlanId(user.plan as PlanId);
      } catch (err) {
        failures.push(err instanceof Error ? err.message : "Credits catalog failed");
      }

      try {
        const query = await adminQueryUser(String(user.id));
        if (!active) return;
        if (query.matched && query.result) {
          setBalance(query.result.balance);
          setPlan(query.result.user.plan || user.plan || "free");
        }
      } catch (err) {
        failures.push(err instanceof Error ? err.message : "User query failed");
      }

      if (user.role === "user") {
        try {
          const services = await fetchUserServices(user.id);
          if (!active) return;
          setGrants(services.grants);
          setCatalog(services.catalog);
        } catch (err) {
          failures.push(err instanceof Error ? err.message : "Services failed");
        }
      }

      // Non-blocking warning — delete still works if secondary loads fail
      if (active && failures.length) {
        setError(failures[0]);
      }
      if (active) setLoading(false);
    })();
    return () => {
      active = false;
    };
  }, [user.id, user.plan, user.role]);

  async function refreshBalance() {
    const query = await adminQueryUser(String(user.id));
    if (query.matched && query.result) {
      setBalance(query.result.balance);
      setPlan(query.result.user.plan || "free");
    }
  }

  async function saveAccess(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const payload: Parameters<typeof updateUser>[1] = {
        role,
        is_active: isActive,
        username: username.trim(),
        full_name: fullName.trim(),
      };
      if (password.trim()) payload.password = password;
      await updateUser(user.id, payload);
      setPassword("");
      setMessage("Account access updated");
      await onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Update failed");
    } finally {
      setBusy(false);
    }
  }

  async function markVerified() {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await updateUser(user.id, { email_verified: true });
      setMessage("Email marked as verified — the customer can use services now");
      await onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Update failed");
    } finally {
      setBusy(false);
    }
  }

  async function resetTwoStep() {
    setResetMfaOpen(false);
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await adminResetMfa(user.id);
      setMessage("Two-step sign-in turned off and the user was signed out everywhere");
      await onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reset failed");
    } finally {
      setBusy(false);
    }
  }

  function confirmMatched(): boolean {
    const typed = deleteConfirm.trim().toLowerCase();
    if (!typed) return false;
    if (typed === "delete") return true;
    if (typed === user.email.toLowerCase()) return true;
    if (user.username && typed === user.username.toLowerCase()) return true;
    return false;
  }

  function requestDelete() {
    setError(null);
    if (!confirmMatched()) {
      setError(
        `Confirmation must be the email (${user.email}), username (@${user.username}), or the word DELETE`
      );
      return;
    }
    setConfirmOpen(true);
  }

  async function onDeleteUser() {
    setDeleting(true);
    setError(null);
    setMessage(null);
    try {
      const res = await deleteUser(user.id, deleteReason.trim() || undefined);
      setConfirmOpen(false);
      setMessage(res.message);
      if (onDeleted) await onDeleted();
      else await onUpdated();
      onClose();
    } catch (err) {
      setConfirmOpen(false);
      setError(err instanceof Error ? err.message : "Delete failed");
    } finally {
      setDeleting(false);
    }
  }

  async function assignPlan() {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const res = await adminAssignPlan({
        user_id: user.id,
        plan_id: planId,
        grant_credits: grantOnAssign,
        billing,
      });
      setBalance(res.balance);
      setPlan(res.plan || planId);
      setMessage(res.message);
      await onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Plan assign failed");
    } finally {
      setBusy(false);
    }
  }

  async function grantPack() {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const res = await adminGrantPack({ user_id: user.id, pack_id: packId });
      setBalance(res.balance);
      setMessage(res.message);
      await onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Pack grant failed");
    } finally {
      setBusy(false);
    }
  }

  async function grantAmount(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const res = await adminGrantCredits({
        user_id: user.id,
        amount: Number(amount),
        note,
      });
      setBalance(res.balance);
      setMessage(res.message);
      await onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Grant failed");
    } finally {
      setBusy(false);
    }
  }

  async function saveServices() {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const data = await updateUserServices(user.id, grants);
      setGrants(data.grants);
      setMessage("Service access updated");
      await onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save services");
    } finally {
      setBusy(false);
    }
  }

  function setAllGrants(on: boolean) {
    const next: Record<string, boolean> = {};
    for (const item of catalog) next[item.id] = on;
    setGrants(next);
  }

  const tabs: { id: Tab; label: string; hide?: boolean }[] = [
    { id: "access", label: "Access" },
    { id: "plan", label: "Plan & credits", hide: user.role === "admin" },
    { id: "services", label: "Services", hide: user.role === "admin" },
    { id: "danger", label: "Delete" },
  ];

  const canDelete = confirmMatched();

  return (
    <>
      <Modal
        open
        size="xl"
        title={user.full_name || user.email}
        subtitle={`@${user.username || "—"} · ${user.email} · ${plan}${
          balance != null ? ` · ${balance.toLocaleString()} credits` : ""
        }`}
        onClose={onClose}
        closeDisabled={deleting || confirmOpen}
        footer={
          tab === "danger" ? (
            <div className="flex flex-wrap justify-end gap-2">
              <button type="button" className="btn-secondary" disabled={deleting} onClick={onClose}>
                Cancel
              </button>
              <button
                type="button"
                className="btn-danger"
                disabled={deleting || busy || !canDelete}
                onClick={requestDelete}
              >
                {deleting ? "Deleting…" : "Delete user permanently"}
              </button>
            </div>
          ) : undefined
        }
      >
        <div className="mb-5 grid grid-cols-2 gap-2 sm:grid-cols-4">
          {tabs
            .filter((t) => !t.hide)
            .map((t) => (
              <button
                key={t.id}
                type="button"
                className={[
                  "tab-btn",
                  tab === t.id ? "tab-btn-active" : "tab-btn-idle",
                  t.id === "danger" && tab !== t.id ? "!text-[var(--bad)]" : "",
                ].join(" ")}
                onClick={() => {
                  setTab(t.id);
                  setError(null);
                  setMessage(null);
                }}
              >
                {t.label}
              </button>
            ))}
        </div>

        {loading && tab !== "danger" ? (
          <div className="py-16">
            <LoadingSpinner label="Loading account…" />
          </div>
        ) : (
          <div className="space-y-5">
            {error && tab !== "danger" ? (
              <div className="alert alert-error">
                {error}
              </div>
            ) : null}
            {error && tab === "danger" ? (
              <div className="alert alert-error">
                {error}
              </div>
            ) : null}
            {message ? (
              <div className="alert alert-success">
                {message}
              </div>
            ) : null}

            {tab === "access" ? (
              <form className="space-y-5" onSubmit={saveAccess}>
                <p className="text-sm text-[var(--ink-mute)]">
                  Update identity, password, role, and sign-in status.
                </p>
                <div className="grid gap-4 sm:grid-cols-2">
                  <label className="block space-y-1.5">
                    <span className="field-label">Full name</span>
                    <input
                      className="input"
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      required
                      minLength={2}
                      maxLength={120}
                    />
                  </label>
                  <label className="block space-y-1.5">
                    <span className="field-label">Username</span>
                    <input
                      className="input"
                      value={username}
                      onChange={(e) => setUsername(e.target.value)}
                      required
                      minLength={3}
                      maxLength={30}
                      pattern="[A-Za-z][A-Za-z0-9._\-]{2,29}"
                      title="3–30 chars; start with a letter; letters, numbers, . _ - only"
                    />
                  </label>
                  <label className="block space-y-1.5 sm:col-span-2">
                    <span className="field-label">New password (optional)</span>
                    <PasswordInput
                      className="input"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      minLength={8}
                      maxLength={128}
                      placeholder="Leave blank to keep current"
                      autoComplete="new-password"
                    />
                    <span className="field-hint">
                      If set: 8–128 characters. Common or easy-to-guess passwords are refused.
                    </span>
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
                  <label className="flex items-end gap-2 pb-3 text-sm text-[var(--ink-soft)]">
                    <input
                      type="checkbox"
                      className="h-4 w-4"
                      checked={isActive}
                      onChange={(e) => setIsActive(e.target.checked)}
                    />
                    Account active
                  </label>
                </div>
                {user.role === "user" ? (
                  <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--line)] px-3 py-2 text-sm">
                    <span className="text-[var(--ink-soft)]">
                      Email{" "}
                      {user.email_verified === false ? (
                        <strong className="text-[var(--warn)]">not verified</strong>
                      ) : (
                        <strong className="text-[var(--ok)]">verified</strong>
                      )}
                      {user.google_linked ? " · signs in with Google" : ""}
                    </span>
                    {user.email_verified === false ? (
                      <button type="button" className="btn-secondary" onClick={markVerified} disabled={busy || deleting}>
                        Mark as verified
                      </button>
                    ) : null}
                  </div>
                ) : null}
                {user.mfa_enabled ? (
                  <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--line)] px-3 py-2 text-sm">
                    <span className="text-[var(--ink-soft)]">
                      Two-step sign-in <strong className="text-[var(--ok)]">on</strong>
                    </span>
                    <button type="button" className="btn-secondary" onClick={() => setResetMfaOpen(true)} disabled={busy || deleting}>
                      Reset (lost phone)
                    </button>
                  </div>
                ) : null}
                <div className="flex flex-wrap gap-2">
                  <button type="submit" className="btn-primary" disabled={busy || deleting}>
                    {busy ? "Saving…" : "Save access"}
                  </button>
                  <button
                    type="button"
                    className="btn-danger-outline"
                    onClick={() => setTab("danger")}
                  >
                    Delete account…
                  </button>
                </div>
              </form>
            ) : null}

            {tab === "plan" ? (
              <div className="space-y-6">
                <KpiGrid cols={3}>
                  <KpiTile
                    label="Plan"
                    value={<span className="capitalize">{plan}</span>}
                    tone="accent"
                  />
                  <KpiTile label="Balance" value={(balance ?? 0).toLocaleString()} />
                  <KpiTile
                    label="Actions"
                    value={
                      <button
                        type="button"
                        className="text-xs font-semibold underline"
                        onClick={() => void refreshBalance()}
                      >
                        Refresh
                      </button>
                    }
                  />
                </KpiGrid>

                <section className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="section-title">Assign plan</h3>
                    <div className="flex items-center gap-2">
                      <div role="group" aria-label="Billing period" className="inline-flex border border-[var(--line)] p-0.5">
                        {(["monthly", "annual"] as const).map((b) => (
                          <button
                            key={b}
                            type="button"
                            aria-pressed={billing === b}
                            onClick={() => setBilling(b)}
                            className={[
                              "px-2.5 py-1 text-xs font-semibold capitalize transition",
                              billing === b
                                ? "bg-[var(--accent-soft)] text-[var(--accent-dark)]"
                                : "text-[var(--ink-mute)] hover:text-[var(--ink)]",
                            ].join(" ")}
                          >
                            {b}
                          </button>
                        ))}
                      </div>
                      <CurrencySelect compact />
                    </div>
                  </div>
                  <div className="grid gap-2 sm:grid-cols-2">
                    {plans.map((p) => (
                      <button
                        key={p.id}
                        type="button"
                        className={[
                          "border px-4 py-3 text-left transition",
                          planId === p.id
                            ? "border-[var(--accent)] bg-[var(--accent-soft)]"
                            : "border-[var(--line)] hover:border-[var(--ink-mute)]",
                        ].join(" ")}
                        onClick={() => setPlanId(p.id as PlanId)}
                      >
                        <div className="flex items-baseline justify-between gap-2">
                          <span className="font-semibold">{p.name}</span>
                          <span className="text-sm text-[var(--ink-mute)]">
                            {billing === "annual" && p.price_usd
                              ? `${formatFromUsd(p.annual_price_usd ?? p.price_usd * 10)}/yr`
                              : `${formatFromUsd(p.price_usd ?? 0)}/mo`}
                          </span>
                        </div>
                        <p className="mt-1 text-xs text-[var(--ink-mute)]">
                          {p.monthly_credits.toLocaleString()} credits / month
                        </p>
                      </button>
                    ))}
                  </div>
                  <label className="flex items-center gap-2 text-sm text-[var(--ink-soft)]">
                    <input
                      type="checkbox"
                      checked={grantOnAssign}
                      onChange={(e) => setGrantOnAssign(e.target.checked)}
                    />
                    Grant this month&apos;s credits now
                  </label>
                  {planId === "free" && plan !== "free" ? (
                    <p className="text-xs text-[var(--ink-mute)]">
                      Moving to Free cancels the paid plan: unused plan credits stay usable for 90 days, pack
                      credits never expire.
                    </p>
                  ) : null}
                  {billing === "annual" ? (
                    <p className="text-xs text-[var(--ink-mute)]">
                      Annual: 10 × the monthly price, billed once upfront. Credits are still added month by
                      month.
                    </p>
                  ) : null}
                  <button
                    type="button"
                    className="btn-primary"
                    disabled={busy}
                    onClick={() => void assignPlan()}
                  >
                    Assign {planId}
                  </button>
                </section>

                <section className="space-y-3 border-t border-[var(--line)] pt-5">
                  <h3 className="section-title">Grant credit pack</h3>
                  <div className="grid gap-2 sm:grid-cols-2">
                    {packs.map((p) => (
                      <button
                        key={p.id}
                        type="button"
                        className={[
                          "border px-4 py-3 text-left transition",
                          packId === p.id
                            ? "border-[var(--accent)] bg-[var(--accent-soft)]"
                            : "border-[var(--line)] hover:border-[var(--ink-mute)]",
                        ].join(" ")}
                        onClick={() => setPackId(p.id)}
                      >
                        <span className="font-semibold">{p.name}</span>
                        <p className="mt-1 text-xs text-[var(--ink-mute)]">
                          {p.credits.toLocaleString()} credits · {formatFromUsd(p.price_usd ?? 0)}
                        </p>
                      </button>
                    ))}
                  </div>
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={busy}
                    onClick={() => void grantPack()}
                  >
                    Grant selected pack
                  </button>
                </section>

                <form
                  className="grid gap-3 border-t border-[var(--line)] pt-5 sm:grid-cols-[1fr_1fr_auto] sm:items-end"
                  onSubmit={grantAmount}
                >
                  <label className="block space-y-1.5">
                    <span className="field-label">Credits</span>
                    <input
                      className="input"
                      type="number"
                      min={1}
                      max={1_000_000}
                      value={amount}
                      onChange={(e) => setAmount(e.target.value)}
                      required
                    />
                    <span className="field-hint">
                      Maximum 1,000,000. For a 50,000-address bulk test, grant 50,000 credits.
                    </span>
                  </label>
                  <label className="block space-y-1.5">
                    <span className="field-label">Note</span>
                    <input
                      className="input"
                      value={note}
                      maxLength={255}
                      onChange={(e) => setNote(e.target.value)}
                      placeholder="Note"
                    />
                  </label>
                  <button type="submit" className="btn-secondary justify-center" disabled={busy}>
                    Grant amount
                  </button>
                </form>
              </div>
            ) : null}

            {tab === "services" ? (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <p className="text-sm text-[var(--ink-mute)]">
                    Enable only the product services this customer should access.
                  </p>
                  <div className="flex flex-wrap gap-2">
                    <button type="button" className="btn-secondary" onClick={() => setAllGrants(true)}>
                      Enable all
                    </button>
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() => setAllGrants(false)}
                    >
                      Disable all
                    </button>
                  </div>
                </div>
                <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2 sm:items-stretch">
                  {catalog.map((item) => (
                    <li
                      key={item.id}
                      className="flex min-h-[3.75rem] items-center justify-between gap-3 border border-[var(--line)] bg-[var(--bg)] px-3 py-3 text-sm"
                    >
                      <span className="min-w-0">
                        <span className="block truncate font-medium">{item.name}</span>
                        <span className="mt-0.5 block truncate text-[10px] uppercase tracking-wide text-[var(--ink-mute)]">
                          {item.group} · {item.id}
                        </span>
                      </span>
                      <input
                        type="checkbox"
                        className="h-4 w-4 shrink-0"
                        checked={Boolean(grants[item.id])}
                        onChange={(e) =>
                          setGrants((prev) => ({ ...prev, [item.id]: e.target.checked }))
                        }
                      />
                    </li>
                  ))}
                </ul>
                <button
                  type="button"
                  className="btn-primary"
                  disabled={busy}
                  onClick={() => void saveServices()}
                >
                  {busy ? "Saving…" : "Save service access"}
                </button>
              </div>
            ) : null}

            {tab === "danger" ? (
              <div className="space-y-5">
                <div className="border border-[var(--bad)] bg-[var(--bg)] p-5">
                  <h3 className="font-display text-lg font-bold text-[var(--bad)]">
                    Delete this account
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-[var(--ink-soft)]">
                    Permanently removes <strong>{user.full_name || "this user"}</strong> (
                    <span className="break-all">{user.email}</span>) from live data — sessions,
                    wallet, ledger, verifications, and bulk jobs. Their name and email are erased
                    after the retention period (30 days by default). Usage totals stay for analytics.
                  </p>

                  <div className="mt-4 card px-4 py-3 text-sm">
                    <p className="field-label">Account to delete</p>
                    <p className="mt-1 break-all font-semibold text-[var(--ink)]">{user.email}</p>
                    <p className="mt-0.5 text-[var(--ink-mute)]">@{user.username || "—"}</p>
                  </div>

                  <div className="mt-5 grid gap-4">
                    <label className="block space-y-1.5">
                      <span className="field-label">Reason (optional)</span>
                      <input
                        className="input"
                        value={deleteReason}
                        onChange={(e) => setDeleteReason(e.target.value)}
                        maxLength={255}
                        placeholder="e.g. Customer offboarded"
                      />
                    </label>
                    <label className="block space-y-1.5">
                      <span className="field-label">Confirm deletion</span>
                      <div className="flex flex-col gap-2 sm:flex-row">
                        <input
                          className="input"
                          value={deleteConfirm}
                          onChange={(e) => setDeleteConfirm(e.target.value)}
                          placeholder={user.email}
                          autoComplete="off"
                          spellCheck={false}
                        />
                        <button
                          type="button"
                          className="btn-secondary shrink-0 whitespace-nowrap"
                          onClick={() => setDeleteConfirm(user.email)}
                        >
                          Use email
                        </button>
                      </div>
                      <span
                        className={[
                          "field-hint",
                          deleteConfirm
                            ? canDelete
                              ? "text-[var(--ok)]"
                              : "text-[var(--bad)]"
                            : "",
                        ].join(" ")}
                      >
                        {deleteConfirm
                          ? canDelete
                            ? "Confirmation matched — you can delete."
                            : `Does not match. Type ${user.email}, @${user.username}, or DELETE`
                          : `Type ${user.email}, username (@${user.username}), or DELETE`}
                      </span>
                    </label>
                  </div>
                </div>
              </div>
            ) : null}
          </div>
        )}
      </Modal>

      <ConfirmDialog
        open={resetMfaOpen}
        title="Reset two-step sign-in"
        message={`Turn off two-step sign-in for ${user.email}? Do this only after confirming who they are. They will be signed out everywhere and can sign in with just their password.`}
        confirmLabel="Turn it off"
        tone="danger"
        busy={busy}
        onCancel={() => setResetMfaOpen(false)}
        onConfirm={() => void resetTwoStep()}
      />
      <ConfirmDialog
        open={confirmOpen}
        title="Confirm permanent delete"
        message={`Remove ${user.email} completely? Live data will be wiped. An analytics archive will be kept.`}
        confirmLabel="Yes, delete forever"
        cancelLabel="Keep account"
        tone="danger"
        busy={deleting}
        onCancel={() => setConfirmOpen(false)}
        onConfirm={() => void onDeleteUser()}
      />
    </>
  );
}
