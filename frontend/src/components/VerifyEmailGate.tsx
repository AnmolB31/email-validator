import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { resendVerificationEmail } from "../api/auth";
import { useAuth } from "../auth/AuthContext";

/**
 * Shown instead of the app until a new account confirms its email address.
 * Re-checks automatically when the tab regains focus (the user usually clicks
 * the link in another tab or on their phone).
 */
export function VerifyEmailGate() {
  const { user, refresh, logout } = useAuth();
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [checking, setChecking] = useState(false);

  useEffect(() => {
    const onFocus = () => void refresh();
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [refresh]);

  async function resend() {
    setSending(true);
    setError(null);
    setMessage(null);
    try {
      setMessage(await resendVerificationEmail());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send the email");
    } finally {
      setSending(false);
    }
  }

  async function checkAgain() {
    setChecking(true);
    setError(null);
    await refresh();
    setChecking(false);
    setMessage("Still waiting for confirmation — open the link in the email we sent you.");
  }

  return (
    <div className="mx-auto max-w-lg py-10">
      <div className="card p-6 sm:p-8">
        <p className="page-eyebrow">One last step</p>
        <h1 className="page-title !mt-2">Verify your email address</h1>
        <p className="mt-3 text-sm text-[var(--ink-soft)]">
          We sent a verification link to <strong className="text-[var(--ink)]">{user?.email}</strong>.
          Open it to activate your account and start using Vali-Mail. The link is valid for 24 hours.
        </p>
        <p className="mt-2 text-xs text-[var(--ink-mute)]">
          Can't find it? Check your spam or promotions folder.
        </p>

        {message ? <p className="alert alert-info mt-5">{message}</p> : null}
        {error ? <p className="alert alert-error mt-5">{error}</p> : null}

        <div className="mt-6 flex flex-wrap gap-3">
          <button type="button" className="btn-primary" onClick={checkAgain} disabled={checking}>
            {checking ? "Checking…" : "I've verified my email"}
          </button>
          <button type="button" className="btn-secondary" onClick={resend} disabled={sending}>
            {sending ? "Sending…" : "Resend link"}
          </button>
        </div>
        <p className="mt-6 text-xs text-[var(--ink-mute)]">
          Wrong address?{" "}
          <Link to="/account" className="font-semibold text-[var(--accent-dark)] hover:underline">
            Change it in account settings
          </Link>
          , or{" "}
          <button type="button" className="font-semibold text-[var(--accent-dark)] hover:underline" onClick={logout}>
            log out
          </button>
          .
        </p>
      </div>
    </div>
  );
}
