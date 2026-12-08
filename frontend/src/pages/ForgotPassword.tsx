import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { requestPasswordReset } from "../api/auth";
import { AuthShell } from "../components/AuthShell";
import { Captcha, useCaptchaSiteKey } from "../components/Captcha";

export function ForgotPassword() {
  const [email, setEmail] = useState("");
  const [sentMessage, setSentMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const captchaSiteKey = useCaptchaSiteKey();
  const [captchaToken, setCaptchaToken] = useState<string | null>(null);
  const [captchaReset, setCaptchaReset] = useState(0);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      setSentMessage(await requestPasswordReset(email.trim(), captchaToken));
      setCaptchaToken(null); // "Send another" shows a fresh check
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send the reset email");
      setCaptchaReset((n) => n + 1); // a CAPTCHA token works once
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <AuthShell
      title="Reset your password"
      subtitle="Enter the email you signed up with and we'll send you a reset link."
    >
      {sentMessage ? (
        <div className="space-y-4">
          <p className="alert alert-success">{sentMessage}</p>
          <p className="text-sm text-[var(--ink-mute)]">
            The link expires after 30 minutes and works once. Didn't get it?{" "}
            <button
              type="button"
              className="font-semibold text-[var(--accent-dark)] hover:underline"
              onClick={() => setSentMessage(null)}
            >
              Send another
            </button>
          </p>
        </div>
      ) : (
        <form className="space-y-4" onSubmit={onSubmit}>
          <label className="block space-y-1.5">
            <span className="field-label">Email</span>
            <input
              className="input"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              autoFocus
            />
          </label>
          <Captcha
            siteKey={captchaSiteKey}
            action="forgot-password"
            onToken={setCaptchaToken}
            resetSignal={captchaReset}
          />
          {error ? <p className="alert alert-error">{error}</p> : null}
          <button
            type="submit"
            className="btn-primary w-full justify-center"
            disabled={submitting || captchaSiteKey === undefined || (!!captchaSiteKey && !captchaToken)}
          >
            {submitting ? "Sending…" : "Send reset link"}
          </button>
        </form>
      )}

      <p className="mt-6 text-sm text-[var(--ink-mute)]">
        Remembered it?{" "}
        <Link className="font-semibold text-[var(--accent-dark)] hover:underline" to="/login">
          Back to sign in
        </Link>
      </p>
    </AuthShell>
  );
}
