import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { confirmEmail } from "../api/auth";
import { useAuth } from "../auth/AuthContext";
import { AuthShell } from "../components/AuthShell";
import { LoadingSpinner } from "../components/LoadingSpinner";

type Phase = "checking" | "done" | "failed";

/** Opened from the link in the verification email. Works signed in or not. */
export function VerifyEmail() {
  const [params] = useSearchParams();
  const [token] = useState(() => params.get("token") || "");
  const { user, refresh } = useAuth();
  const [phase, setPhase] = useState<Phase>(token ? "checking" : "failed");
  const [error, setError] = useState(
    "This verification link is invalid or has expired. Sign in and request a new one."
  );
  const started = useRef(false);

  useEffect(() => {
    if (token) window.history.replaceState(null, "", window.location.pathname);
    // Run once (React StrictMode mounts effects twice in development)
    if (!token || started.current) return;
    started.current = true;
    confirmEmail(token)
      .then(async () => {
        await refresh();
        setPhase("done");
      })
      .catch((err) => {
        if (err instanceof Error && err.message) setError(err.message);
        setPhase("failed");
      });
  }, [token, refresh]);

  return (
    <AuthShell title="Email verification" subtitle="Confirming that this address belongs to you.">
      {phase === "checking" ? <LoadingSpinner label="Verifying your email…" /> : null}

      {phase === "done" ? (
        <div className="space-y-4">
          <p className="alert alert-success">
            Your email address is confirmed.{" "}
            {user ? "Your account is active." : "Sign in with this address to continue."}
          </p>
          <Link className="btn-primary w-full justify-center" to={user ? "/" : "/login"} replace>
            {user ? "Go to dashboard" : "Sign in"}
          </Link>
        </div>
      ) : null}

      {phase === "failed" ? (
        <div className="space-y-4">
          <p className="alert alert-error">{error}</p>
          <Link className="btn-primary w-full justify-center" to={user ? "/" : "/login"} replace>
            {user ? "Back to your account" : "Sign in to request a new link"}
          </Link>
        </div>
      ) : null}
    </AuthShell>
  );
}
