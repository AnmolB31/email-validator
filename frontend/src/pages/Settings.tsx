import { FormEvent, useEffect, useState } from "react";
import { DeliveryResultsCard } from "../components/DeliveryResultsCard";
import { PageHeader } from "../components/PageHeader";
import {
  addRule,
  createApiKey,
  deleteRule,
  listApiKeys,
  listRules,
  revokeApiKey,
  type AddressRuleInfo,
  type ApiKeyInfo,
} from "../api/account";

function fmt(date: string | null): string {
  return date ? new Date(date).toLocaleString() : "Never";
}

export function SettingsPage() {
  const [keys, setKeys] = useState<ApiKeyInfo[]>([]);
  const [rules, setRules] = useState<AddressRuleInfo[]>([]);
  const [keyName, setKeyName] = useState("");
  const [newKey, setNewKey] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [ruleValue, setRuleValue] = useState("");
  const [ruleKind, setRuleKind] = useState<"allow" | "block">("block");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function load() {
    try {
      const [k, r] = await Promise.all([listApiKeys(), listRules()]);
      setKeys(k);
      setRules(r);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load settings");
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function onCreateKey(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const created = await createApiKey(keyName.trim() || "API key");
      setNewKey(created.key);
      setCopied(false);
      setKeyName("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create key");
    } finally {
      setBusy(false);
    }
  }

  async function onRevoke(id: number) {
    if (!window.confirm("Revoke this key? Apps using it will stop working immediately.")) return;
    try {
      await revokeApiKey(id);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not revoke key");
    }
  }

  async function onAddRule(e: FormEvent) {
    e.preventDefault();
    if (!ruleValue.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await addRule(ruleValue.trim(), ruleKind);
      setRuleValue("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add entry");
    } finally {
      setBusy(false);
    }
  }

  async function onDeleteRule(id: number) {
    try {
      await deleteRule(id);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not remove entry");
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Settings"
        title="API keys & lists"
        description="Create API keys for your own software and keep an allow / block list that overrides results for addresses or domains you already know."
      />

      {error ? (
        <p className="alert alert-error">
          {error}
        </p>
      ) : null}

      <section className="card space-y-4 p-6">
        <div>
          <h2 className="font-display text-lg font-semibold text-ink">API keys</h2>
          <p className="mt-1 text-sm text-ink-mute">
            Send the key in the <code className="border border-line px-1">X-API-Key</code> header.
            Treat it like a password. Up to 10 active keys.
          </p>
        </div>

        {newKey ? (
          <div className="border border-ok bg-accent-soft p-4">
            <p className="text-sm font-semibold text-ink">Your new key — copy it now, it won't be shown again:</p>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <code className="break-all border border-line bg-[var(--bg)] px-2 py-1 text-sm">{newKey}</code>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => {
                  void navigator.clipboard?.writeText(newKey).then(() => setCopied(true));
                }}
              >
                {copied ? "Copied" : "Copy"}
              </button>
              <button type="button" className="btn-secondary" onClick={() => setNewKey(null)}>
                Done
              </button>
            </div>
          </div>
        ) : null}

        <form className="flex flex-wrap gap-3" onSubmit={onCreateKey}>
          <input
            className="input max-w-xs"
            placeholder="Key name, e.g. CRM sync"
            value={keyName}
            maxLength={80}
            onChange={(e) => setKeyName(e.target.value)}
          />
          <button type="submit" className="btn-primary" disabled={busy}>
            Create key
          </button>
        </form>

        {keys.length ? (
          <ul className="divide-y divide-[var(--line)] border-t border-line">
            {keys.map((k) => (
              <li key={k.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div>
                  <p className="text-sm font-medium text-ink">{k.name}</p>
                  <p className="font-mono text-xs text-ink-mute">
                    {k.prefix}… · created {fmt(k.created_at)} · last used {fmt(k.last_used_at)}
                  </p>
                </div>
                <button type="button" className="btn-secondary" onClick={() => void onRevoke(k.id)}>
                  Revoke
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-ink-mute">No API keys yet.</p>
        )}
      </section>

      <section className="card space-y-4 p-6">
        <div>
          <h2 className="font-display text-lg font-semibold text-ink">Allow / block list</h2>
          <p className="mt-1 text-sm text-ink-mute">
            Add an email address or a whole domain. Blocked entries always come back invalid;
            allowed entries always come back valid — in single checks, batch API and bulk jobs.
          </p>
        </div>
        <form className="flex flex-wrap gap-3" onSubmit={onAddRule}>
          <input
            className="input max-w-sm"
            placeholder="name@company.com or company.com"
            value={ruleValue}
            onChange={(e) => setRuleValue(e.target.value)}
          />
          <select
            className="input max-w-[9rem]"
            value={ruleKind}
            onChange={(e) => setRuleKind(e.target.value as "allow" | "block")}
          >
            <option value="block">Block</option>
            <option value="allow">Allow</option>
          </select>
          <button type="submit" className="btn-primary" disabled={busy || !ruleValue.trim()}>
            Add
          </button>
        </form>
        {rules.length ? (
          <ul className="divide-y divide-[var(--line)] border-t border-line">
            {rules.map((r) => (
              <li key={r.id} className="flex items-center justify-between gap-3 py-2.5">
                <p className="text-sm text-ink">
                  <span
                    className={[
                      "mr-2 inline-flex border px-2 py-0.5 text-[11px] font-bold uppercase tracking-[0.14em]",
                      r.kind === "block"
                        ? "border-bad text-bad"
                        : "border-ok text-ok",
                    ].join(" ")}
                  >
                    {r.kind}
                  </span>
                  {r.value}
                  <span className="ml-2 text-xs text-ink-mute">({r.target})</span>
                </p>
                <button type="button" className="btn-secondary" onClick={() => void onDeleteRule(r.id)}>
                  Remove
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-ink-mute">Your list is empty.</p>
        )}
      </section>

      <DeliveryResultsCard />
    </div>
  );
}
