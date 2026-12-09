import { Link, useLocation } from "react-router-dom";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { PageHeader } from "../components/PageHeader";
import { ServiceIcon } from "../components/ServiceIcon";
import { useCredits } from "../credits/CreditsContext";
import { SERVICES_CATALOG } from "../data/servicesCatalog";

export function Services() {
  const { hasService, loading, serviceCatalog } = useCredits();
  const location = useLocation();
  const denied =
    location.state && typeof location.state === "object" && "denied" in location.state
      ? String((location.state as { denied?: string }).denied || "")
      : "";

  const columns = SERVICES_CATALOG.map((column) => ({
    ...column,
    items: column.items.filter((item) => hasService(item.id)),
  })).filter((column) => column.items.length > 0);

  const deniedName =
    serviceCatalog.find((s) => s.id === denied)?.name ||
    SERVICES_CATALOG.flatMap((c) => c.items).find((i) => i.id === denied)?.title ||
    denied;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Services"
        title="All services"
        description="The tools your provider has enabled for your account."
      />

      {denied ? (
        <div className="alert alert-warning">
          <strong>{deniedName || "That service"}</strong> is not enabled for your account. Ask your
          provider to grant access, or pick from the services below.
        </div>
      ) : null}

      {loading ? (
        <LoadingSpinner page label="Loading your service access…" />
      ) : columns.length === 0 ? (
        <div className="card px-6 py-10 text-sm text-[var(--ink-mute)]">
          No product services are enabled for your account yet. Contact your provider to enable
          validation, bulk, or deliverability tools.
        </div>
      ) : (
        <section
          className={[
            "grid gap-px overflow-hidden rounded-lg border border-line bg-line",
            columns.length >= 3 ? "lg:grid-cols-3" : columns.length === 2 ? "lg:grid-cols-2" : "",
          ].join(" ")}
        >
          {columns.map((column) => (
            <div key={column.id} className="bg-surface-elevated p-6">
              <h2 className="text-lg font-semibold text-ink">{column.title}</h2>
              <ul className="mt-5 space-y-5">
                {column.items.map((item) => (
                  <li key={item.id}>
                    <Link to={item.path} className="group flex gap-4">
                      <span className="mt-0.5 grid h-9 w-9 shrink-0 place-items-center border border-line text-ink transition group-hover:border-accent group-hover:bg-accent-soft group-hover:text-accent-dark">
                        <ServiceIcon name={item.icon} className="h-4 w-4" />
                      </span>
                      <span>
                        <span className="flex items-center gap-2">
                          <span className="text-[15px] font-semibold text-ink group-hover:underline group-hover:decoration-accent group-hover:underline-offset-4">
                            {item.title}
                          </span>
                          {item.preview ? (
                            <span className="badge bg-info-soft text-info">Preview</span>
                          ) : null}
                        </span>
                        <span className="mt-1 block text-sm leading-snug text-ink-mute">
                          {item.description}
                        </span>
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </section>
      )}
    </div>
  );
}
