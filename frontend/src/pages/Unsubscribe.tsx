import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { subscribeNewsletter, unsubscribeNewsletter } from "../api/client";
import { AuthShell } from "../components/AuthShell";

type Phase = "confirm" | "done" | "resubscribed";

/**
 * Opened from the Unsubscribe link in a newsletter email. Asks before acting, so mail
 * scanners that open every link can't unsubscribe anyone. Works signed in or not.
 */
export function Unsubscribe() {
  const [params] = useSearchParams();
  const email = params.get("e") || "";
  const token = params.get("t") || "";
  const [phase, setPhase] = useState<Phase>("confirm");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(
    email && token ? null : "This unsubscribe link is incomplete. Please use the link from the latest email."
  );

  async function run(action: () => Promise<unknown>, next: Phase) {
    setBusy(true);
    setError(null);
    try {
      await action();
      setPhase(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthShell
      title={phase === "confirm" ? "Unsubscribe" : phase === "done" ? "You're unsubscribed" : "Welcome back"}
      subtitle={
        phase === "confirm"
          ? "Stop receiving the Vali-Mail newsletter."
          : phase === "done"
            ? "We won't send you newsletter emails anymore."
            : "You're subscribed to the Vali-Mail newsletter again."
      }
    >
      <div className="space-y-4">
        {email ? (
          <p className="rounded-lg border border-[var(--line)] bg-[var(--bg-soft)] px-4 py-3 text-sm text-[var(--ink-soft)]">
            <span className="block text-xs font-semibold uppercase tracking-wide text-[var(--ink-mute)]">Email address</span>
            <span className="break-all font-medium text-[var(--ink)]">{email}</span>
          </p>
        ) : null}

        {error ? <p className="alert alert-error">{error}</p> : null}

        {phase === "confirm" && email && token ? (
          <>
            <button
              type="button"
              className="btn-primary w-full justify-center"
              disabled={busy}
              onClick={() => void run(() => unsubscribeNewsletter(email, token), "done")}
            >
              {busy ? "Unsubscribing…" : "Unsubscribe"}
            </button>
            <p className="text-xs text-[var(--ink-mute)]">
              Emails about your account, like password resets, aren&apos;t affected.
            </p>
          </>
        ) : null}

        {phase === "done" ? (
          <>
            <p className="alert alert-success">Done. It can take a moment for an email that was already on its way to arrive.</p>
            <button
              type="button"
              className="btn-secondary w-full justify-center"
              disabled={busy}
              onClick={() => void run(() => subscribeNewsletter(email), "resubscribed")}
            >
              {busy ? "Subscribing…" : "Unsubscribed by mistake? Subscribe again"}
            </button>
          </>
        ) : null}

        {phase === "resubscribed" ? <p className="alert alert-success">Thanks! You&apos;re on the list again.</p> : null}

        <Link className="block text-center text-sm font-semibold text-[var(--accent-dark)] hover:underline" to="/">
          Go to the Vali-Mail website
        </Link>
      </div>
    </AuthShell>
  );
}
