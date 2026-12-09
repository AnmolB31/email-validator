import { FormEvent, useState } from "react";
import type { MfaChallenge } from "../api/auth";
import { ApiError } from "../api/http";
import { AuthShell } from "../components/AuthShell";
import { Captcha, useCaptchaSiteKey } from "../components/Captcha";
import { GoogleSignInButton } from "../components/GoogleSignInButton";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { PasswordInput } from "../components/PasswordInput";

export function Login() {
  const { user, loading, login, completeMfa } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from;

  // Dev convenience only: never pre-fill credentials in a production build
  const [email, setEmail] = useState(import.meta.env.DEV ? "admin@example.com" : "");
  const [password, setPassword] = useState(import.meta.env.DEV ? "Admin@12345" : "");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  // After a few wrong passwords the server asks for the CAPTCHA (risk-based)
  const captchaSiteKey = useCaptchaSiteKey();
  const [captchaNeeded, setCaptchaNeeded] = useState(false);
  const [captchaToken, setCaptchaToken] = useState<string | null>(null);
  const [captchaReset, setCaptchaReset] = useState(0);
  // Two-step sign-in: the password passed, now the authenticator code
  const [challenge, setChallenge] = useState<MfaChallenge | null>(null);
  const [code, setCode] = useState("");

  if (!loading && user) {
    const dest = from || (user.role === "admin" ? "/admin" : "/");
    return <Navigate to={dest} replace />;
  }

  function goAfterSignIn(signedIn: { role: string }) {
    const dest = from || (signedIn.role === "admin" ? "/admin" : "/");
    navigate(dest, { replace: true });
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const result = await login(email.trim(), password, captchaNeeded ? captchaToken : null);
      if ("mfa_required" in result) {
        setChallenge(result);
        setCode("");
      } else {
        goAfterSignIn(result);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
      if (err instanceof ApiError && err.data.captcha_required === true) setCaptchaNeeded(true);
      if (captchaNeeded) setCaptchaReset((n) => n + 1); // a CAPTCHA token works once
    } finally {
      setSubmitting(false);
    }
  }

  async function onSubmitCode(e: FormEvent) {
    e.preventDefault();
    if (!challenge) return;
    setSubmitting(true);
    setError(null);
    try {
      goAfterSignIn(await completeMfa(challenge.mfa_token, code.trim()));
    } catch (err) {
      setError(err instanceof Error ? err.message : "That code didn't work");
      // The challenge expired: start again from the password
      if (err instanceof ApiError && err.status === 401 && /expired/i.test(err.message)) setChallenge(null);
    } finally {
      setSubmitting(false);
    }
  }

  if (challenge) {
    return (
      <AuthShell title="Two-step sign-in" subtitle="Enter the 6-digit code from your authenticator app.">
        <form className="space-y-4" onSubmit={onSubmitCode}>
          <label className="block space-y-1.5">
            <span className="field-label">Authentication code</span>
            <input
              className="input text-center font-mono text-lg tracking-[0.3em]"
              inputMode="numeric"
              autoComplete="one-time-code"
              autoFocus
              value={code}
              onChange={(e) => setCode(e.target.value)}
              maxLength={32}
              placeholder="123456"
              required
            />
          </label>
          <p className="text-xs text-[var(--ink-mute)]">
            Lost your phone? Enter one of your recovery codes instead (like <span className="font-mono">abcde-fghjk</span>).
          </p>
          {error ? <p className="alert alert-error">{error}</p> : null}
          <button type="submit" className="btn-primary w-full justify-center" disabled={submitting || code.trim().length < 6}>
            {submitting ? "Checking…" : "Verify and sign in"}
          </button>
          <button
            type="button"
            className="w-full text-sm font-semibold text-[var(--accent-dark)] hover:underline"
            onClick={() => {
              setChallenge(null);
              setError(null);
            }}
          >
            Back to sign in
          </button>
        </form>
      </AuthShell>
    );
  }

  return (
    <AuthShell title="Sign in" subtitle="Welcome back. Sign in to your workspace.">
        <GoogleSignInButton mode="signin" onSuccess={goAfterSignIn} onError={setError} onMfa={setChallenge} />
        <form className="space-y-4" onSubmit={onSubmit}>
          <label className="block space-y-1.5">
            <span className="field-label">
              Email
            </span>
            <input
              className="input"
              type="email"
              autoComplete="username"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </label>
          <label className="block space-y-1.5">
            <span className="flex items-center justify-between">
              <span className="field-label">Password</span>
              <Link
                className="text-xs font-semibold text-[var(--accent-dark)] hover:underline"
                to="/forgot-password"
              >
                Forgot password?
              </Link>
            </span>
            <PasswordInput
              className="input"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </label>

          {captchaNeeded ? (
            <Captcha siteKey={captchaSiteKey} action="login" onToken={setCaptchaToken} resetSignal={captchaReset} />
          ) : null}

          {error ? <p className="alert alert-error">{error}</p> : null}

          <button
            type="submit"
            className="btn-primary w-full justify-center"
            disabled={submitting || (captchaNeeded && !!captchaSiteKey && !captchaToken)}
          >
            {submitting ? "Signing in…" : "Sign in"}
          </button>
        </form>

        <p className="mt-6 text-sm text-[var(--ink-mute)]">
          No account?{" "}
          <Link className="font-semibold text-[var(--accent-dark)] hover:underline" to="/register">
            Create one
          </Link>
        </p>
        {import.meta.env.DEV ? (
          <p className="mt-3 text-xs text-[var(--ink-mute)]">
            Development admin: <code className="code-chip">admin@example.com</code> /{" "}
            <code className="code-chip">Admin@12345</code>
          </p>
        ) : null}
    </AuthShell>
  );
}
