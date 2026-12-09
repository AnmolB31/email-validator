import { FormEvent, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { resetPassword, verifyResetToken } from "../api/auth";
import { setStoredToken } from "../api/http";
import { AuthShell } from "../components/AuthShell";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { PasswordRules, passwordMeetsRules } from "../components/PasswordRules";
import { PasswordInput } from "../components/PasswordInput";

type Phase = "checking" | "invalid" | "form" | "done";

export function ResetPassword() {
  const [params] = useSearchParams();
  // Read once, then drop it from the address bar / browser history
  const [token] = useState(() => params.get("token") || "");
  const [phase, setPhase] = useState<Phase>(token ? "checking" : "invalid");
  const [invalidReason, setInvalidReason] = useState(
    "This reset link is invalid or has expired. Request a new one."
  );
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (token) window.history.replaceState(null, "", window.location.pathname);
    if (!token) return;
    let cancelled = false;
    verifyResetToken(token)
      .then(() => !cancelled && setPhase("form"))
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof Error && err.message) setInvalidReason(err.message);
        setPhase("invalid");
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!passwordMeetsRules(password)) {
      setError("Choose a password that meets all the requirements below.");
      return;
    }
    if (password !== confirm) {
      setError("The two passwords do not match.");
      return;
    }
    setSubmitting(true);
    try {
      const msg = await resetPassword(token, password);
      // Every session was signed out on the server; drop ours too
      setStoredToken(null);
      setMessage(msg);
      setPhase("done");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not reset the password");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <AuthShell title="Choose a new password" subtitle="Your new password signs you out on every device.">
      {phase === "checking" ? <LoadingSpinner label="Checking your reset link…" /> : null}

      {phase === "invalid" ? (
        <div className="space-y-4">
          <p className="alert alert-error">{invalidReason}</p>
          <Link className="btn-primary w-full justify-center" to="/forgot-password">
            Request a new link
          </Link>
        </div>
      ) : null}

      {phase === "form" ? (
        <form className="space-y-4" onSubmit={onSubmit}>
          <label className="block space-y-1.5">
            <span className="field-label">New password</span>
            <PasswordInput
              className="input"
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={8}
              maxLength={128}
              autoFocus
            />
          </label>
          <PasswordRules password={password} />
          <label className="block space-y-1.5">
            <span className="field-label">Confirm new password</span>
            <PasswordInput
              className="input"
              autoComplete="new-password"
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
              required
              maxLength={128}
            />
          </label>
          {error ? <p className="alert alert-error">{error}</p> : null}
          <button type="submit" className="btn-primary w-full justify-center" disabled={submitting}>
            {submitting ? "Saving…" : "Reset password"}
          </button>
        </form>
      ) : null}

      {phase === "done" ? (
        <div className="space-y-4">
          <p className="alert alert-success">{message}</p>
          <Link className="btn-primary w-full justify-center" to="/login" replace>
            Sign in
          </Link>
        </div>
      ) : null}
    </AuthShell>
  );
}
