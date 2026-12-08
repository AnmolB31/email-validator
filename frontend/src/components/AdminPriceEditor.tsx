import { useEffect, useState } from "react";
import { adminFetchPricing, adminUpdatePricing, type AdminPriceItem, type AdminPriceList } from "../api/credits";
import { ConfirmDialog } from "./ConfirmDialog";
import { LoadingSpinner } from "./LoadingSpinner";

const MAX_PRICE = 1_000_000;

const usd = (value: number) =>
  `$${value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

/** A valid price in USD (more than 0, at most 2 decimals), else null */
function parsePrice(text: string): number | null {
  if (!/^\d+(\.\d{1,2})?$/.test(text.trim())) return null;
  const value = Number(text);
  return value > 0 && value <= MAX_PRICE ? value : null;
}

const cents = (value: number) => Math.round(value * 100);

type Props = {
  /** Called after prices are saved, to reload the catalog shown on the page */
  onSaved: () => void;
};

/** Admin → Plans & pricing: set the price of each paid plan and pack (USD). */
export function AdminPriceEditor({ onSaved }: Props) {
  const [list, setList] = useState<AdminPriceList | null>(null);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [saving, setSaving] = useState(false);

  const load = (data: AdminPriceList) => {
    setList(data);
    setDraft(Object.fromEntries(data.items.map((i) => [i.id, i.price_usd.toFixed(2)])));
  };

  useEffect(() => {
    adminFetchPricing()
      .then(load)
      .catch((err) => setError(err instanceof Error ? err.message : "Could not load prices"));
  }, []);

  if (!list) {
    return error ? <p className="alert alert-error">{error}</p> : <LoadingSpinner label="Loading prices…" />;
  }

  const invalid = list.items.filter((i) => parsePrice(draft[i.id] ?? "") === null);
  const changed = list.items.filter((i) => {
    const value = parsePrice(draft[i.id] ?? "");
    return value !== null && cents(value) !== cents(i.price_usd);
  });

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      const prices = Object.fromEntries(changed.map((i) => [i.id, parsePrice(draft[i.id])]));
      load(await adminUpdatePricing(prices));
      setNotice(`Saved ${changed.length} price${changed.length === 1 ? "" : "s"}.`);
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save prices");
    } finally {
      setSaving(false);
      setConfirming(false);
    }
  };

  const table = (kind: AdminPriceItem["kind"], title: string) => (
    <div className="card table-wrap">
      <table className="data-table w-full min-w-[720px]">
        <thead>
          <tr>
            <th>{title}</th>
            <th>Credits</th>
            <th>Price (USD){kind === "plan" ? " / month" : ""}</th>
            {kind === "plan" ? <th>Annual</th> : null}
            <th>Per 1,000 checks</th>
            <th>Default</th>
          </tr>
        </thead>
        <tbody>
          {list.items
            .filter((i) => i.kind === kind)
            .map((item) => {
              const value = parsePrice(draft[item.id] ?? "");
              const isChanged = changed.includes(item);
              const isDefault = value !== null && cents(value) === cents(item.default_price_usd);
              return (
                <tr key={item.id}>
                  <td className="font-medium text-[var(--ink)]">
                    {item.name}
                    {isChanged ? <span className="badge ml-2 text-[var(--warn)]">Unsaved</span> : null}
                  </td>
                  <td>{item.credits.toLocaleString()}</td>
                  <td>
                    <div className="flex items-center gap-1">
                      <span className="text-[var(--ink-mute)]">$</span>
                      <input
                        className={`w-28 border bg-[var(--bg)] px-2 py-1.5 text-sm ${
                          value === null ? "border-[var(--bad)]" : "border-[var(--line)]"
                        }`}
                        inputMode="decimal"
                        aria-label={`${item.name} price in USD`}
                        aria-invalid={value === null}
                        value={draft[item.id] ?? ""}
                        onChange={(e) => {
                          setNotice(null);
                          setDraft((d) => ({ ...d, [item.id]: e.target.value }));
                        }}
                      />
                    </div>
                  </td>
                  {kind === "plan" ? (
                    <td>{value === null ? "—" : usd(value * list.annual_months_charged)}</td>
                  ) : null}
                  <td>{value === null ? "—" : usd((value / item.credits) * 1000)}</td>
                  <td className="whitespace-nowrap text-xs text-[var(--ink-mute)]">
                    {usd(item.default_price_usd)}
                    {isDefault ? null : (
                      <button
                        type="button"
                        className="ml-2 text-[var(--accent-dark)] hover:underline"
                        onClick={() => setDraft((d) => ({ ...d, [item.id]: item.default_price_usd.toFixed(2) }))}
                      >
                        Reset
                      </button>
                    )}
                  </td>
                </tr>
              );
            })}
        </tbody>
      </table>
    </div>
  );

  return (
    <section className="space-y-3">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 className="font-display text-xl font-bold tracking-tight">Edit prices</h2>
          <p className="mt-1 text-sm text-[var(--ink-mute)]">
            Prices are in USD, the billing currency. The annual price is always{" "}
            {list.annual_months_charged} × the monthly price. The Free plan stays free.
          </p>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            className="btn-secondary"
            disabled={changed.length === 0 && invalid.length === 0}
            onClick={() => load(list)}
          >
            Discard
          </button>
          <button
            type="button"
            className="btn-primary"
            disabled={changed.length === 0 || invalid.length > 0}
            onClick={() => setConfirming(true)}
          >
            Save {changed.length ? `${changed.length} ` : ""}change{changed.length === 1 ? "" : "s"}
          </button>
        </div>
      </div>

      {error ? <p className="alert alert-error">{error}</p> : null}
      {notice ? <p className="alert alert-success">{notice}</p> : null}
      {invalid.length ? (
        <p className="alert alert-warning">
          Enter a price above $0 with at most 2 decimals for: {invalid.map((i) => i.name).join(", ")}.
        </p>
      ) : null}

      {table("plan", "Subscription plan")}
      {table("pack", "Credit pack")}

      <ConfirmDialog
        open={confirming}
        title="Change prices?"
        message={`${changed
          .map((i) => `${i.name}: ${usd(i.price_usd)} → ${usd(parsePrice(draft[i.id]) ?? 0)}`)
          .join("; ")}. Customers see the new prices on the Pricing page within ${
          list.cache_seconds
        } seconds, and revenue analytics (MRR) uses them too.`}
        confirmLabel="Save prices"
        busy={saving}
        onConfirm={save}
        onCancel={() => setConfirming(false)}
      />
    </section>
  );
}
