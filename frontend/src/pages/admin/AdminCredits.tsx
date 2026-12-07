import { FormEvent, useEffect, useState } from "react";
import { listUsers, type AuthUser } from "../../api/auth";
import {
  adminAssignPlan,
  adminGrantCredits,
  adminGrantPack,
  fetchCreditsMe,
  type CreditPack,
  type PlanId,
  type PlanInfo,
} from "../../api/credits";
import { LoadingSpinner } from "../../components/LoadingSpinner";

export function AdminCreditsPage() {
  const [users, setUsers] = useState<AuthUser[]>([]);
  const [packs, setPacks] = useState<CreditPack[]>([]);
  const [plans, setPlans] = useState<PlanInfo[]>([]);
  const [userId, setUserId] = useState<number | "">("");
  const [amount, setAmount] = useState("100");
  const [note, setNote] = useState("Admin top-up");
  const [packId, setPackId] = useState("topup_1500");
  const [planId, setPlanId] = useState<PlanId>("starter");
  const [grantOnAssign, setGrantOnAssign] = useState(true);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const [u, me] = await Promise.all([listUsers(), fetchCreditsMe()]);
        if (!active) return;
        setUsers(u.items);
        setPacks(me.packs);
        setPlans(me.plans);
        if (u.items[0]) setUserId(u.items[0].id);
        if (me.packs[0]) setPackId(me.packs[0].id);
        const defaultPlan = me.plans.find((p) => p.id === "starter") ?? me.plans[0];
        if (defaultPlan) setPlanId(defaultPlan.id as PlanId);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Failed to load");
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  async function onGrantAmount(e: FormEvent) {
    e.preventDefault();
    if (userId === "") return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const res = await adminGrantCredits({
        user_id: Number(userId),
        amount: Number(amount),
        note,
      });
      setMessage(`${res.message}. New balance: ${res.balance}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Grant failed");
    } finally {
      setBusy(false);
    }
  }

  async function onGrantPack(e: FormEvent) {
    e.preventDefault();
    if (userId === "") return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const res = await adminGrantPack({ user_id: Number(userId), pack_id: packId });
      setMessage(`${res.message}. New balance: ${res.balance}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Pack grant failed");
    } finally {
      setBusy(false);
    }
  }

  async function onAssignPlan(e: FormEvent) {
    e.preventDefault();
    if (userId === "") return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const res = await adminAssignPlan({
        user_id: Number(userId),
        plan_id: planId,
        grant_credits: grantOnAssign,
      });
      setMessage(`${res.message}. Balance: ${res.balance}. Plan: ${res.plan ?? planId}`);
      const refreshed = await listUsers();
      setUsers(refreshed.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Plan assign failed");
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return (
      <div className="py-16">
        <LoadingSpinner label="Loading credit tools…" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <header className="border-b border-line pb-5">
        <p className="text-[11px] font-bold uppercase tracking-[0.22em] text-[var(--accent-dark)]">
          Admin
        </p>
        <h1 className="page-title">Credits & plans</h1>
        <p className="mt-2 text-sm text-[var(--ink-mute)]">
          Assign a named plan (monthly allotment), grant packs, or top up a custom amount. Hard-stop
          still applies at zero.
        </p>
      </header>

      {error ? <p className="alert alert-error">{error}</p> : null}
      {message ? <p className="text-sm text-[var(--ok)]">{message}</p> : null}

      <label className="block space-y-1.5">
        <span className="text-xs font-semibold uppercase tracking-wide text-[var(--ink-mute)]">
          Target user
        </span>
        <select
          className="w-full border border-[var(--line)] bg-[var(--bg)] px-3 py-2 text-sm"
          value={userId}
          onChange={(e) => setUserId(Number(e.target.value))}
        >
          {users.map((u) => (
            <option key={u.id} value={u.id}>
              {u.full_name} — {u.email} ({u.role}
              {u.plan ? ` · ${u.plan}` : ""})
            </option>
          ))}
        </select>
      </label>

      <section className="card p-5">
        <h2 className="text-sm font-bold uppercase tracking-[0.14em] text-[var(--ink-mute)]">
          Assign plan
        </h2>
        <form className="mt-4 grid gap-3" onSubmit={onAssignPlan}>
          <select
            className="w-full border border-[var(--line)] bg-[var(--bg)] px-3 py-2 text-sm"
            value={planId}
            onChange={(e) => setPlanId(e.target.value as PlanId)}
          >
            {plans.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} — {p.monthly_credits.toLocaleString()} cr / mo
              </option>
            ))}
          </select>
          <label className="flex items-center gap-2 text-sm text-[var(--ink-soft)]">
            <input
              type="checkbox"
              checked={grantOnAssign}
              onChange={(e) => setGrantOnAssign(e.target.checked)}
            />
            Grant this month&apos;s credits now
          </label>
          <button type="submit" className="btn-primary justify-center" disabled={busy}>
            Assign plan
          </button>
        </form>
      </section>

      <section className="card p-5">
        <h2 className="text-sm font-bold uppercase tracking-[0.14em] text-[var(--ink-mute)]">
          Grant amount
        </h2>
        <form className="mt-4 grid gap-3 sm:grid-cols-2" onSubmit={onGrantAmount}>
          <input
            className="border border-[var(--line)] bg-[var(--bg)] px-3 py-2 text-sm"
            type="number"
            min={1}
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            required
          />
          <input
            className="border border-[var(--line)] bg-[var(--bg)] px-3 py-2 text-sm"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Note"
          />
          <button type="submit" className="btn-secondary sm:col-span-2 justify-center" disabled={busy}>
            Grant credits
          </button>
        </form>
      </section>

      <section className="card p-5">
        <h2 className="text-sm font-bold uppercase tracking-[0.14em] text-[var(--ink-mute)]">
          Grant pack
        </h2>
        <form className="mt-4 grid gap-3 sm:grid-cols-[1fr_auto]" onSubmit={onGrantPack}>
          <select
            className="border border-[var(--line)] bg-[var(--bg)] px-3 py-2 text-sm"
            value={packId}
            onChange={(e) => setPackId(e.target.value)}
          >
            {packs.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} ({p.credits.toLocaleString()} credits)
              </option>
            ))}
          </select>
          <button type="submit" className="btn-secondary justify-center" disabled={busy}>
            Grant pack
          </button>
        </form>
      </section>
    </div>
  );
}
