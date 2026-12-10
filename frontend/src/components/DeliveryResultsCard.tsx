import { FormEvent, useEffect, useState } from "react";
import { ConfirmDialog } from "./ConfirmDialog";
import {
  addDeliveryResults,
  clearDeliveryResults,
  getDeliveryResults,
  type DeliveryCounts,
} from "../api/account";

const EMAIL_RE = /[^\s@,;<>"'()]+@[^\s@,;<>"'()]+\.[^\s@,;<>"'()]+/g;
const CHUNK = 5000; // most the API takes in one call

/** Settings card: report which addresses bounced or got your mail, to sharpen later checks. */
export function DeliveryResultsCard() {
  const [counts, setCounts] = useState<DeliveryCounts | null>(null);
  const [text, setText] = useState("");
  const [result, setResult] = useState<"delivered" | "hard_bounce">("hard_bounce");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmClear, setConfirmClear] = useState(false);

  useEffect(() => {
    getDeliveryResults().then(setCounts, () => setError("Could not load your delivery results"));
  }, []);

  const emails = [...new Set((text.match(EMAIL_RE) ?? []).map((e) => e.toLowerCase()))];

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await action();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void run(async () => {
      let saved = 0;
      for (let i = 0; i < emails.length; i += CHUNK) {
        const res = await addDeliveryResults(emails.slice(i, i + CHUNK), result);
        saved += res.saved;
        setCounts(res);
      }
      setText("");
      setMessage(`Saved ${saved.toLocaleString()} ${saved === 1 ? "address" : "addresses"}.`);
    });
  }

  function onClear() {
    setConfirmClear(false);
    void run(async () => {
      await clearDeliveryResults();
      setCounts({ delivered: 0, hard_bounce: 0 });
      setMessage("All delivery results deleted.");
    });
  }

  const total = (counts?.delivered ?? 0) + (counts?.hard_bounce ?? 0);

  return (
    <section className="card space-y-4 p-6">
      <div>
        <h2 className="font-display text-lg font-semibold text-ink">Campaign results</h2>
        <p className="mt-1 text-sm text-ink-mute">
          Tell us which addresses bounced or received your last campaign. Your next checks of those
          addresses will be more accurate, above all at companies that accept mail for any address.
          We keep a scrambled fingerprint of each address, not the address itself.
        </p>
      </div>

      {error ? <p className="alert alert-error">{error}</p> : null}
      {message ? <p className="alert alert-success" role="status">{message}</p> : null}

      <form className="space-y-3" onSubmit={onSubmit}>
        <label className="block text-sm font-medium text-ink">
          These addresses
          <select
            className="input mt-1 block max-w-sm"
            value={result}
            onChange={(e) => setResult(e.target.value as "delivered" | "hard_bounce")}
          >
            <option value="hard_bounce">Hard-bounced</option>
            <option value="delivered">Were delivered</option>
          </select>
        </label>
        <label className="block text-sm font-medium text-ink">
          Email addresses
          <textarea
            className="input mt-1 min-h-28 font-mono"
            placeholder="Paste addresses, or choose a CSV or text file below"
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
        </label>
        <input
          type="file"
          accept=".csv,.txt,text/csv,text/plain"
          aria-label="Choose a CSV or text file"
          className="block text-sm text-ink-mute file:mr-3 file:cursor-pointer file:rounded-full file:border file:border-solid file:border-line file:bg-transparent file:px-4 file:py-2 file:text-sm file:font-medium file:text-ink"
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) void file.text().then(setText);
            e.target.value = "";
          }}
        />
        <button type="submit" className="btn-primary" disabled={busy || !emails.length}>
          {emails.length ? `Save ${emails.length.toLocaleString()}` : "Save"}
        </button>
      </form>

      {counts && total > 0 ? (
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
          <p className="text-sm text-ink-mute">
            On file: {counts.hard_bounce.toLocaleString()} bounced, {counts.delivered.toLocaleString()} delivered
          </p>
          <button type="button" className="btn-secondary" disabled={busy} onClick={() => setConfirmClear(true)}>
            Delete all
          </button>
        </div>
      ) : null}

      <ConfirmDialog
        open={confirmClear}
        title="Delete all campaign results?"
        message="Your next checks will no longer use them. This cannot be undone."
        confirmLabel="Delete all"
        tone="danger"
        onConfirm={onClear}
        onCancel={() => setConfirmClear(false)}
      />
    </section>
  );
}
