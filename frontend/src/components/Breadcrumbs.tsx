import { Fragment } from "react";
import { Link, useLocation } from "react-router-dom";
import { SERVICES_CATALOG } from "../data/servicesCatalog";

type Crumb = { label: string; to: string };

// Page names as the menus show them. Every page sits under its area's home page.
const APP_PAGES: Record<string, string> = {
  "/verify": "Verify",
  "/bulk": "Bulk",
  "/history": "History",
  "/services": "Services",
  "/pricing": "Pricing",
  "/credits": "Credits & billing",
  "/api-docs": "API",
  "/settings": "API keys & lists",
  "/account": "Account settings",
};
const ADMIN_PAGES: Record<string, string> = {
  "/admin/users": "Users",
  "/admin/uploads": "Uploads",
  "/admin/plans": "Pricing",
  "/admin/analytics": "Analytics",
  "/admin/queries": "Queries",
  "/admin/account": "Account settings",
};
const SERVICE_PAGES: Record<string, string> = Object.fromEntries(
  SERVICES_CATALOG.flatMap((column) => column.items).map((item) => [item.path, item.title])
);

function trailFor(pathname: string): Crumb[] {
  const path = pathname.replace(/\/+$/, "") || "/";
  if (path === "/admin" || path.startsWith("/admin/")) {
    const page = ADMIN_PAGES[path];
    return page ? [{ label: "Admin", to: "/admin" }, { label: page, to: path }] : [];
  }
  const home = { label: "Overview", to: "/" };
  if (path.startsWith("/services/") && SERVICE_PAGES[path]) {
    return [home, { label: "Services", to: "/services" }, { label: SERVICE_PAGES[path], to: path }];
  }
  const page = APP_PAGES[path];
  return page ? [home, { label: page, to: path }] : [];
}

/**
 * Where this page sits ("Overview › Services › Email Scoring"), each step a link back.
 * Shown in the small label above the page title; a top-level page keeps its plain `fallback` label.
 */
export function Breadcrumbs({ fallback }: { fallback?: string }) {
  const trail = trailFor(useLocation().pathname);
  if (trail.length < 2) return fallback ? <p className="page-eyebrow">{fallback}</p> : null;
  return (
    <nav aria-label="Breadcrumb">
      <ol className="flex flex-wrap items-center gap-x-1.5 gap-y-1 text-xs font-semibold uppercase tracking-[0.14em]">
        {trail.map((crumb, i) => {
          const last = i === trail.length - 1;
          return (
            <Fragment key={crumb.to}>
              {i > 0 ? (
                <li aria-hidden className="text-[var(--ink-mute)]">
                  <svg viewBox="0 0 16 16" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="2">
                    <path d="M6 3l5 5-5 5" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                </li>
              ) : null}
              <li className="min-w-0">
                {last ? (
                  <span aria-current="page" className="text-[var(--accent-dark)]">
                    {crumb.label}
                  </span>
                ) : (
                  <Link
                    to={crumb.to}
                    className="text-[var(--ink-mute)] transition-colors hover:text-[var(--accent-dark)] hover:underline hover:underline-offset-4"
                  >
                    {crumb.label}
                  </Link>
                )}
              </li>
            </Fragment>
          );
        })}
      </ol>
    </nav>
  );
}
