import { lazy } from "react";
import { Navigate, Outlet, useLocation } from "react-router-dom";
import { ErrorPage } from "../components/ErrorPage";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { useAuth } from "./AuthContext";

const Landing = lazy(() => import("../pages/Landing").then((mod) => ({ default: mod.Landing })));

export function ProtectedRoute({ adminOnly = false }: { adminOnly?: boolean }) {
  const { user, loading, unreachable, isAdmin } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--bg)]">
        <LoadingSpinner label="Checking session…" />
      </div>
    );
  }

  if (!user && unreachable) {
    return (
      <ErrorPage
        code="Connection problem"
        mood="asleep"
        title="We can't reach Vali-Mail right now"
        description="The server is not responding. It may be starting up or briefly down. You are still signed in: try again in a moment."
        retry
      />
    );
  }

  if (!user) {
    // Visitors who are not signed in see the public website on the home page
    if (!adminOnly && location.pathname === "/") return <Landing />;
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  // Admins are providers — keep them in the admin console, never the product suite
  if (!adminOnly && isAdmin) {
    return <Navigate to="/admin" replace />;
  }

  if (adminOnly && !isAdmin) {
    return <Navigate to="/" replace />;
  }

  return <Outlet />;
}
