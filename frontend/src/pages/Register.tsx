import { FormEvent, useState } from "react";
import { AuthShell } from "../components/AuthShell";
import { Captcha, useCaptchaSiteKey } from "../components/Captcha";
import { GoogleSignInButton } from "../components/GoogleSignInButton";
import { PasswordRules } from "../components/PasswordRules";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { PasswordInput } from "../components/PasswordInput";

export function Register() {
  const { user, loading, register } = useAuth();
  const navigate = useNavigate();

  const [fullName, setFullName] = useState("");
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const captchaSiteKey = useCaptchaSiteKey();
  const [captchaToken, setCaptchaToken] = useState<string | null>(null);
  const [captchaReset, setCaptchaReset] = useState(0);

  if (!loading && user) return <Navigate to="/" replace />;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await register(email.trim(), username.trim(), password, fullName.trim(), captchaToken);
      navigate("/", { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed");
      setCaptchaReset((n) => n + 1); // a CAPTCHA token works once
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <AuthShell title="Create your account" subtitle="Start verifying emails in a minute.">
        <GoogleSignInButton
          mode="signup"
          onSuccess={() => navigate("/", { replace: true })}
          onError={setError}
        />
        <form className="space-y-4" onSubmit={onSubmit}>
          <label className="block space-y-1.5">
            <span className="field-label">
              Full name
            </span>
            <input
              className="input"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              required
              minLength={2}
              maxLength={120}
              autoComplete="name"
            />
          </label>
          <label className="block space-y-1.5">
            <span className="field-label">
              Username
            </span>
            <input
              className="input"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              required
              minLength={3}
              maxLength={30}
              pattern="[A-Za-z][A-Za-z0-9._\-]{2,29}"
              title="3–30 chars; start with a letter; letters, numbers, . _ - only"
              autoComplete="username"
            />
            <span className="block text-[11px] text-[var(--ink-mute)]">
              Unique. Starts with a letter; letters, numbers, dots, underscores, hyphens.
            </span>
          </label>
          <label className="block space-y-1.5">
            <span className="field-label">
              Email
            </span>
            <input
              className="input"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              autoComplete="email"
            />
          </label>
          <label className="block space-y-1.5">
            <span className="field-label">
              Password
            </span>
            <PasswordInput
              className="input"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={8}
              maxLength={128}
              autoComplete="new-password"
            />
            <PasswordRules password={password} />
          </label>

          <Captcha siteKey={captchaSiteKey} action="signup" onToken={setCaptchaToken} resetSignal={captchaReset} />

          {error ? <p className="alert alert-error">{error}</p> : null}

          <button
            type="submit"
            className="btn-primary w-full justify-center"
            disabled={submitting || captchaSiteKey === undefined || (!!captchaSiteKey && !captchaToken)}
          >
            {submitting ? "Creating…" : "Create account"}
          </button>
        </form>

        <p className="mt-6 text-sm text-[var(--ink-mute)]">
          Already registered?{" "}
          <Link className="font-semibold text-[var(--accent-dark)] hover:underline" to="/login">
            Sign in
          </Link>
        </p>
    </AuthShell>
  );
}
