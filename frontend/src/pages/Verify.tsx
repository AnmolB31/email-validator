import { FormEvent, useEffect, useRef, useState } from "react";
import { PageHeader } from "../components/PageHeader";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { verifyEmail } from "../api/client";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { StatusBadge } from "../components/StatusBadge";
import { useCredits } from "../credits/CreditsContext";
import type { VerifyResponse } from "../types";

function display(value: string | number | boolean | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  return String(value);
}

function Meta({
  label,
  value,
  accent,
}: {
  label: string;
  value: string;
  accent?: "ok" | "bad";
}) {
  return (
    <div className="border-b border-line py-3 sm:border-b-0 sm:border-r sm:px-4 sm:py-4 last:sm:border-r-0">
      <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-ink-mute">{label}</p>
      <p
        className={[
          "mt-1 break-all text-sm font-semibold",
          accent === "ok" ? "text-ok" : accent === "bad" ? "text-bad" : "text-ink",
        ].join(" ")}
      >
        {value}
      </p>
    </div>
  );
}

export function Verify() {
  const { outOfCredits, refresh: refreshCredits } = useCredits();
  const location = useLocation();
  const initialEmail =
    typeof (location.state as { email?: unknown } | null)?.email === "string"
      ? (location.state as { email: string }).email
      : "";
  const [email, setEmail] = useState(initialEmail);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<VerifyResponse | null>(null);
  const navigate = useNavigate();
  const autoStarted = useRef(false);

  async function run(address: string) {
    setLoading(true);
    setError(null);
    try {
      setResult(await verifyEmail(address));
      await refreshCredits();
    } catch (err) {
      setResult(null);
      setError(err instanceof Error ? err.message : "Verification failed");
      await refreshCredits();
    } finally {
      setLoading(false);
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (!email.trim() || loading || outOfCredits) return;
    void run(email.trim());
  }

  // An address sent from the dashboard is checked straight away, exactly once: the ref covers
  // React's double effect in development, and clearing the history state stops a refresh or
  // Back from checking (and charging) it again.
  useEffect(() => {
    if (!initialEmail.trim() || autoStarted.current) return;
    autoStarted.current = true;
    navigate(location.pathname, { replace: true, state: null });
    void run(initialEmail.trim());
  }, []);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Verify"
        title="Verify an email"
        description="Checks syntax, domain, MX records, disposable and role addresses, the mail server and catch-all behaviour in one pass."
      />

      <form onSubmit={onSubmit} className="card p-5 sm:p-6">
        <label htmlFor="email" className="field-label">
          Email address
        </label>
        <div className="mt-3 flex flex-col gap-3 sm:flex-row">
          <input
            id="email"
            className="input"
            type="text"
            autoComplete="email"
            placeholder="name@company.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            disabled={loading}
          />
          <button
            type="submit"
            className="btn-primary shrink-0 sm:min-w-[140px]"
            disabled={loading || !email.trim() || outOfCredits}
          >
            {loading ? "Working..." : outOfCredits ? "Out of credits" : "Verify"}
          </button>
        </div>
        {outOfCredits ? (
          <p className="mt-4 alert alert-error">
            Wallet empty — verification paused.{" "}
            <Link className="underline" to="/credits">
              View credits
            </Link>
          </p>
        ) : null}
        {loading ? (
          <div className="mt-4">
            <LoadingSpinner label="Running validation pipeline…" />
          </div>
        ) : null}
        {error ? (
          <p className="mt-4 alert alert-error">{error}</p>
        ) : null}
      </form>

      {result ? (
        <section className="animate-rise space-y-8">
          <div className="card overflow-hidden">
            <div className="flex flex-wrap items-start justify-between gap-4 border-b border-line px-5 py-5">
              <div>
                <p className="text-[11px] font-bold uppercase tracking-[0.18em] text-ink-mute">
                  Result
                </p>
                <p className="display mt-2 break-all text-2xl sm:text-3xl">{result.email}</p>
                <div className="mt-3 flex flex-wrap items-center gap-3">
                  <StatusBadge status={result.status} />
                  <span className="text-sm text-ink-mute">
                    Risk {result.risk} · Score{" "}
                    <span className="font-semibold text-ink tabular-nums">{Math.round(result.score)}</span>
                  </span>
                </div>
                <p
                  className={[
                    "mt-3 inline-flex border px-2.5 py-1 text-[11px] font-bold uppercase tracking-[0.14em]",
                    (result.send_recommendation || "caution") === "safe_to_send"
                      ? "border-[var(--ok)] text-[var(--ok)]"
                      : (result.send_recommendation || "caution") === "do_not_send"
                        ? "border-[var(--bad)] text-[var(--bad)]"
                        : "border-[var(--warn)] text-[var(--warn)]",
                  ].join(" ")}
                >
                  {(result.send_recommendation || "caution") === "safe_to_send"
                    ? "Likely deliverable · not guaranteed"
                    : (result.send_recommendation || "caution") === "do_not_send"
                      ? "Do not send"
                      : "Send with caution"}
                </p>
              </div>
              <div className="flex flex-col gap-2">
                <div className="min-w-[120px] border border-line px-4 py-3 text-center">
                  <p className="text-[10px] font-bold uppercase tracking-[0.16em] text-ink-mute">Score</p>
                  <p className="display mt-1 text-4xl tabular-nums">{Math.round(result.score)}</p>
                </div>
                <button
                  type="button"
                  className="btn-secondary text-xs"
                  onClick={async () => {
                    await navigator.clipboard.writeText(JSON.stringify(result, null, 2));
                  }}
                >
                  Copy JSON
                </button>
              </div>
            </div>

            <div className="grid sm:grid-cols-2 lg:grid-cols-3">
              <Meta
                label="Status"
                value={display(result.status)}
                accent={result.status === "valid" ? "ok" : result.status === "invalid" ? "bad" : undefined}
              />
              <Meta label="Sub-status" value={display(result.sub_status || "None")} />
              <Meta label="Confidence" value={display(result.confidence || "low")} />
              <Meta label="Free email" value={display(result.free_email)} />
              <Meta label="Did you mean" value={display(result.did_you_mean)} />
              <Meta label="Account" value={display(result.account)} />
              <Meta label="Domain" value={display(result.domain)} />
              <Meta label="Domain age days" value={display(result.domain_age_days)} />
              <Meta label="SMTP provider" value={display(result.smtp_provider)} />
              <Meta label="MX found" value={display(result.mx_found)} />
              <Meta label="MX record" value={display(result.mx_record)} />
              <Meta label="Estimated first name" value={display(result.firstname)} />
              <Meta label="Estimated last name" value={display(result.lastname)} />
            </div>

            {result.did_you_mean ? (
              <div className="border-t border-line bg-accent-soft px-5 py-3 text-sm text-ink">
                Possible typo. Try{" "}
                <button
                  type="button"
                  className="font-semibold underline underline-offset-2"
                  onClick={() => setEmail(result.did_you_mean || "")}
                >
                  {result.did_you_mean}
                </button>
              </div>
            ) : null}
          </div>

          <div>
            <h2 className="display text-2xl">Verification gates</h2>
            <p className="mt-2 max-w-2xl text-sm text-ink-mute">
              Required gates decide deliverability basics. Optional gates adjust risk when SMTP is
              inconclusive.
            </p>
            <div className="mt-5 grid gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-2 [&>*:last-child:nth-child(odd)]:sm:col-span-2">
              {(result.verification_gates || []).map((gate) => (
                <div key={gate.id} className="bg-surface-elevated px-4 py-4">
                  <div className="flex items-center justify-between gap-3">
                    <p className="text-sm font-semibold">{gate.label}</p>
                    <span
                        className={`text-[11px] font-bold uppercase tracking-[0.14em] ${
                          gate.state === "pass"
                            ? "text-ok"
                            : gate.state === "unknown"
                              ? "text-[var(--ink-mute)]"
                              : gate.required
                                ? "text-bad"
                                : "text-warn"
                        }`}
                    >
                        {gate.state === "pass"
                          ? "Pass"
                          : gate.state === "unknown"
                            ? "Unknown"
                            : gate.required
                              ? "Fail"
                              : "Flag"}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-ink-mute">
                    {gate.required ? "Required · " : "Optional · "}
                    {gate.detail}
                  </p>
                </div>
              ))}
            </div>
          </div>

          {result.score_reasons.length > 0 ? (
            <div className="border border-line px-5 py-4">
              <p className="text-[11px] font-bold uppercase tracking-[0.18em] text-ink-mute">
                Score explanation
              </p>
              <ul className="mt-3 space-y-2 text-sm text-ink-soft">
                {result.score_reasons.map((reason) => (
                  <li key={reason} className="flex gap-2">
                    <span className="text-accent">—</span>
                    <span>{reason}</span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          <div className="grid gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-2 [&>*:last-child:nth-child(odd)]:sm:col-span-2">
            {[
              ["Syntax", result.checks.syntax.status, result.checks.syntax.reason],
              ["Domain", result.checks.domain.status, result.checks.domain.reason],
              [
                "MX",
                result.checks.mx.status,
                result.checks.mx.reason ||
                  result.checks.mx.hosts
                    ?.slice(0, 2)
                    .map((h) => h.host)
                    .join(", "),
              ],
              [
                "Disposable",
                result.checks.disposable.value ? "true" : "false",
                result.checks.disposable.value ? "Temporary domain risk" : "Not disposable",
              ],
              [
                "Role-based",
                result.checks.role_based.value ? "true" : "false",
                result.checks.role_based.prefix
                  ? `Prefix: ${result.checks.role_based.prefix}`
                  : "Personal-looking local part",
              ],
              [
                "SMTP",
                `${result.checks.smtp.status}${result.checks.smtp.confident ? " (confident signal)" : " (unconfirmed)"}`,
                result.checks.smtp.reason,
              ],
              [
                "Catch-all",
                result.checks.catch_all.value === null
                  ? "unknown"
                  : String(result.checks.catch_all.value),
                result.checks.catch_all.reason,
              ],
            ].map(([label, status, detail]) => (
              <div key={String(label)} className="bg-surface-elevated px-4 py-4">
                <div className="flex items-center justify-between gap-3">
                  <p className="text-sm font-semibold">{label}</p>
                  <span className="text-[11px] font-bold uppercase tracking-[0.14em] text-ink-mute">
                    {String(status)}
                  </span>
                </div>
                {detail ? <p className="mt-2 text-xs text-ink-mute">{String(detail)}</p> : null}
              </div>
            ))}
          </div>
        </section>
      ) : null}
    </div>
  );
}
