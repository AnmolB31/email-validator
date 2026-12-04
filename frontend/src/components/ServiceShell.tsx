import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { PageHeader } from "./PageHeader";

export function ServiceShell({
  eyebrow = "Services",
  title,
  subtitle,
  preview = false,
  children,
}: {
  eyebrow?: string;
  title: string;
  subtitle: string;
  /** Simulated tool (no real network data): shows a clear Preview badge */
  preview?: boolean;
  children: ReactNode;
}) {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={eyebrow}
        title={
          <span className="inline-flex flex-wrap items-center gap-3">
            {title}
            {preview ? <span className="badge bg-info-soft text-info">Preview</span> : null}
          </span>
        }
        description={subtitle}
        actions={
          <Link to="/services" className="btn-secondary">
            All services
          </Link>
        }
      />
      {children}
    </div>
  );
}
