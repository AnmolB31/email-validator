import type { ReactNode } from "react";

export type KpiTone = "neutral" | "good" | "warn" | "bad" | "accent";

const DOT: Record<KpiTone, string> = {
  neutral: "bg-[var(--ink-mute)]",
  good: "bg-[var(--ok)]",
  warn: "bg-[var(--warn)]",
  bad: "bg-[var(--bad)]",
  accent: "bg-[var(--accent)]",
};

type Props = {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  tone?: KpiTone;
  className?: string;
};

/** Uniform KPI tile used across admin + product surfaces. */
export function KpiTile({ label, value, hint, tone = "neutral", className = "" }: Props) {
  return (
    <div className={["kpi-tile", className].filter(Boolean).join(" ")}>
      <span className={["kpi-tile__dot", DOT[tone]].join(" ")} aria-hidden />
      <div className="kpi-tile__body">
        <p className="kpi-tile__label">{label}</p>
        <p className="kpi-tile__value">{value}</p>
        {hint != null && hint !== "" ? <p className="kpi-tile__hint">{hint}</p> : null}
      </div>
    </div>
  );
}

type GridProps = {
  children: ReactNode;
  cols?: 2 | 3 | 4 | 6 | 8;
  className?: string;
};

/** Consistent KPI grid — equal-height tiles. */
export function KpiGrid({ children, cols = 4, className = "" }: GridProps) {
  const colClass =
    cols === 2
      ? "sm:grid-cols-2"
      : cols === 3
        ? "sm:grid-cols-2 lg:grid-cols-3"
        : cols === 6
          ? "sm:grid-cols-3 lg:grid-cols-6"
          : cols === 8
            ? "sm:grid-cols-2 md:grid-cols-4 xl:grid-cols-8"
            : "sm:grid-cols-2 lg:grid-cols-4";

  return (
    <div className={["kpi-grid grid grid-cols-2 gap-2", colClass, className].filter(Boolean).join(" ")}>
      {children}
    </div>
  );
}
