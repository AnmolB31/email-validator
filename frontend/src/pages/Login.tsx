import { FormEvent, useState } from "react";
import { AuthShell } from "../components/AuthShell";
import { GoogleSignInButton } from "../components/GoogleSignInButton";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";

export function Login() {
  const { user, loading, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from;

  // Dev convenience only: never pre-fill credentials in a production build
  const [email, setEmail] = useState(import.meta.env.DEV ? "admin@example.com" : "");
  const [password, setPassword] = useState(import.meta.env.DEV ? "Admin@12345" : "");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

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
      goAfterSignIn(await login(email.trim(), password));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <AuthShell title="Sign in" subtitle="Welcome back. Sign in to your workspace.">
        <GoogleSignInButton mode="signin" onSuccess={goAfterSignIn} onError={setError} />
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
            <input
              className="input"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </label>

          {error ? <p className="alert alert-error">{error}</p> : null}

          <button type="submit" className="btn-primary w-full justify-center" disabled={submitting}>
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
