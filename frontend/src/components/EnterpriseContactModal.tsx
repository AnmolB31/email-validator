import { useEffect, useState, type FormEvent } from "react";
import { ENTERPRISE_VOLUMES, submitEnterpriseInquiry, type EnterpriseVolume } from "../api/credits";
import { useAuth } from "../auth/AuthContext";
import { Modal } from "./Modal";

const MESSAGE_MAX = 2000;

type Props = {
  open: boolean;
  onClose: () => void;
  /** A plan chosen on the pricing page, e.g. "Growth plan (billed annually)"; omit for Enterprise */
  plan?: string;
};

/** "Contact team" form for the Enterprise offer, or to ask for a plan, on the pricing page. */
export function EnterpriseContactModal({ open, onClose, plan }: Props) {
  const { user } = useAuth();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [company, setCompany] = useState("");
  const [volume, setVolume] = useState<EnterpriseVolume | "">("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState(false);

  // Start every opening fresh, prefilled from the signed-in account
  useEffect(() => {
    if (!open) return;
    setName(user?.full_name ?? "");
    setEmail(user?.email ?? "");
    setCompany("");
    setVolume(plan ? "not_sure" : "");
    setMessage(plan ? `I'd like the ${plan}.` : "");
    setError(null);
    setSent(false);
  }, [open, user, plan]);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!volume) return;
    setBusy(true);
    setError(null);
    try {
      await submitEnterpriseInquiry({ name, email, company, monthly_volume: volume, message });
      setSent(true);
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : "Could not send your request. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      closeDisabled={busy}
      title={sent ? "Request sent" : plan ? `Choose the ${plan}` : "Contact our team"}
      footer={
        sent ? (
          <div key="sent" className="flex justify-end">
            <button type="button" className="btn-primary" onClick={onClose}>
              Done
            </button>
          </div>
        ) : (
          <div key="form" className="flex flex-wrap items-center justify-end gap-3">
            <button type="button" className="btn-secondary" onClick={onClose} disabled={busy}>
              Cancel
            </button>
            <button type="submit" form="enterprise-contact-form" className="btn-primary" disabled={busy}>
              {busy ? "Sending…" : "Send request"}
            </button>
          </div>
        )
      }
    >
      {sent ? (
        <div className="py-4 text-center">
          <span
            aria-hidden
            className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-[var(--ok-soft)] text-xl font-bold text-[var(--ok)]"
          >
            ✓
          </span>
          <p className="mt-4 font-semibold">Thanks, {name.split(" ")[0] || "there"}!</p>
          <p className="mx-auto mt-1 max-w-sm text-sm text-[var(--ink-mute)]">
            Our team will contact you at <span className="font-medium text-[var(--ink)]">{email}</span>{" "}
            {plan ? `to set up the ${plan}.` : `with pricing for ${company}.`}
          </p>
        </div>
      ) : (
        <form id="enterprise-contact-form" className="grid gap-4 sm:grid-cols-2" onSubmit={onSubmit}>
          <p className="text-sm text-[var(--ink-mute)] sm:col-span-2">
            {plan
              ? `Send this request and our team will move your account to the ${plan}.`
              : "Tell us about your volume and we'll prepare custom Enterprise pricing for you."}
          </p>
          {error ? <p className="alert alert-error sm:col-span-2">{error}</p> : null}
          <label className="block space-y-1.5">
            <span className="field-label">Full name</span>
            <input
              className="input"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
              maxLength={120}
              autoComplete="name"
            />
          </label>
          <label className="block space-y-1.5">
            <span className="field-label">Work email</span>
            <input
              className="input"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              maxLength={255}
              autoComplete="email"
            />
          </label>
          <label className="block space-y-1.5">
            <span className="field-label">Company</span>
            <input
              className="input"
              value={company}
              onChange={(e) => setCompany(e.target.value)}
              required
              maxLength={160}
              autoComplete="organization"
            />
          </label>
          {plan ? null : (
            <label className="block space-y-1.5">
              <span className="field-label">Monthly volume</span>
              <select
                className="input"
                value={volume}
                onChange={(e) => setVolume(e.target.value as EnterpriseVolume)}
                required
              >
                <option value="" disabled>
                  Select…
                </option>
                {ENTERPRISE_VOLUMES.map((v) => (
                  <option key={v.value} value={v.value}>
                    {v.label}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label className="block space-y-1.5 sm:col-span-2">
            <span className="field-label">
              What do you need? <span className="font-normal normal-case text-[var(--ink-mute)]">(optional)</span>
            </span>
            <textarea
              className="input min-h-[110px] resize-y"
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              maxLength={MESSAGE_MAX}
              placeholder="Use case, integrations, billing preferences…"
            />
            <span className="field-hint block text-right">
              {message.length.toLocaleString()} / {MESSAGE_MAX.toLocaleString()}
            </span>
          </label>
        </form>
      )}
    </Modal>
  );
}
