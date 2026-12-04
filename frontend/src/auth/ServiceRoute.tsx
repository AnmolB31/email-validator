import { Navigate, Outlet, useLocation } from "react-router-dom";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { useCredits } from "../credits/CreditsContext";
import { SERVICE_ROUTES } from "../data/servicesCatalog";

/** Blocks product routes the provider has not granted this customer. */
export function ServiceRoute({ service }: { service: string }) {
  const { hasService, loading } = useCredits();
  const location = useLocation();

  if (loading) {
    return (
      <div className="py-16">
        <LoadingSpinner label="Checking service access…" />
      </div>
    );
  }

  if (!hasService(service)) {
    return <Navigate to="/services" replace state={{ from: location.pathname, denied: service }} />;
  }

  return <Outlet />;
}

/** Resolve grant key from a pathname (including nested service paths). */
export function serviceIdForPath(pathname: string): string | null {
  return SERVICE_ROUTES[pathname] ?? null;
}
