import { useEffect, useState } from "react";
import { adminFetchFreeCredits, adminUpdateFreeCredits, type AdminFreeCredits } from "../api/credits";
import { ConfirmDialog } from "./ConfirmDialog";
import { LoadingSpinner } from "./LoadingSpinner";

const MAX_CREDITS = 1_000_000;
const fmt = (n: number) => n.toLocaleString("en-US");

/** A whole number of credits from 0 to 1,000,000, else null */
function parseCredits(text: string): number | null {
  if (!/^\d+$/.test(text.trim())) return null;
  const value = Number(text);
  return value <= MAX_CREDITS ? value : null;
}

/** Admin → Plans & pricing: the Free plan's monthly credits (also what new accounts start with). */
export function AdminFreeCreditsEditor({ onSaved }: { onSaved: () => void }) {
  const [data, setData] = useState<AdminFreeCredits | null>(null);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [pending, setPending] = useState<number | null | undefined>(undefined); // undefined = no dialog
  const [saving, setSaving] = useState(false);

  const load = (next: AdminFreeCredits) => {
    setData(next);
    setDraft(String(next.credits));
  };

  useEffect(() => {
    adminFetchFreeCredits()
      .then(load)
      .catch((err) => setError(err instanceof Error ? err.message : "Could not load the free credits"));
  }, []);

  if (!data) {
    return error ? <p className="alert alert-error">{error}</p> : <LoadingSpinner label="Loading free credits…" />;
  }

  const value = parseCredits(draft);
  const changed = value !== null && value !== data.credits;

  const save = async () => {
    const target = pending ?? null;
    setSaving(true);
    setError(null);
    try {
      load(await adminUpdateFreeCredits(target));
      setNotice(
        target === null
          ? `Back to the default of ${fmt(data.default_credits)} credits.`
          : `Saved: ${fmt(target)} free credits a month.`
      );
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save");
    } finally {
      setSaving(false);
      setPending(undefined);
    }
  };

  return (
    <section className="space-y-3">
      <div>
        <h2 className="font-display text-xl font-bold tracking-tight">Free plan credits</h2>
        <p className="mt-1 text-sm text-[var(--ink-mute)]">
          Every new account starts with this many credits, and Free accounts are topped back up to it on the 1st of
          each month (unused credits don&apos;t roll over). Credits from packs or admin grants are never taken away.
        </p>
      </div>

      <div className="card flex flex-col gap-4 p-5 sm:flex-row sm:items-end sm:justify-between">
        <label className="block space-y-1.5">
          <span className="field-label">Credits per month</span>
          <span className="flex items-center gap-3">
            <input
              className="input w-40 tabular-nums"
              inputMode="numeric"
              value={draft}
              onChange={(e) => {
                setDraft(e.target.value);
                setNotice(null);
              }}
              aria-invalid={value === null}
            />
            <span className="text-sm text-[var(--ink-mute)]">
              {data.customized ? `Default: ${fmt(data.default_credits)}` : "Using the default"}
            </span>
          </span>
        </label>
        <div className="flex flex-wrap gap-2">
          {data.customized ? (
            <button type="button" className="btn-secondary" disabled={saving} onClick={() => setPending(null)}>
              Reset to {fmt(data.default_credits)}
            </button>
          ) : null}
          <button type="button" className="btn-primary" disabled={!changed || saving} onClick={() => setPending(value)}>
            Save
          </button>
        </div>
      </div>

      {value === null ? (
        <p className="alert alert-warning">Enter a whole number from 0 to {fmt(MAX_CREDITS)}.</p>
      ) : null}
      {error ? <p className="alert alert-error">{error}</p> : null}
      {notice ? <p className="alert alert-success">{notice}</p> : null}

      <ConfirmDialog
        open={pending !== undefined}
        title="Change the free credits?"
        message={`${fmt(data.credits)} → ${fmt(pending ?? data.default_credits)} credits a month. New sign-ups get the new amount within ${data.cache_seconds} seconds; existing Free accounts get it at their next monthly top-up on the 1st. The Pricing page updates too.`}
        confirmLabel="Save"
        busy={saving}
        onConfirm={save}
        onCancel={() => setPending(undefined)}
      />
    </section>
  );
}
