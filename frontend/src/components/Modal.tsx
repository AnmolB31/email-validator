import { useEffect, type ReactNode } from "react";
import { createPortal } from "react-dom";

type Props = {
  open: boolean;
  title: string;
  subtitle?: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  size?: "sm" | "md" | "lg" | "xl";
  closeDisabled?: boolean;
  layer?: "base" | "top";
};

const SIZE: Record<NonNullable<Props["size"]>, string> = {
  sm: "max-w-md",
  md: "max-w-lg",
  lg: "max-w-2xl",
  xl: "max-w-4xl",
};

export function Modal({
  open,
  title,
  subtitle,
  onClose,
  children,
  footer,
  size = "md",
  closeDisabled = false,
  layer = "base",
}: Props) {
  useEffect(() => {
    if (!open) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape" && !closeDisabled) onClose();
    }
    window.addEventListener("keydown", onKey);
    const prevOverflow = document.body.style.overflow;
    const prevPadding = document.body.style.paddingRight;
    const scrollbar = window.innerWidth - document.documentElement.clientWidth;
    document.body.style.overflow = "hidden";
    if (scrollbar > 0) document.body.style.paddingRight = `${scrollbar}px`;
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = prevOverflow;
      document.body.style.paddingRight = prevPadding;
    };
  }, [open, onClose, closeDisabled]);

  if (!open || typeof document === "undefined") return null;

  return createPortal(
    <div
      className={[
        "fixed inset-0 flex items-center justify-center p-3 sm:p-6",
        layer === "top" ? "z-[80]" : "z-[60]",
      ].join(" ")}
      role="presentation"
      onClick={() => {
        if (!closeDisabled) onClose();
      }}
    >
      {/* Full-viewport scrim — hides page chrome so the dialog is the only focus */}
      <div className="absolute inset-0 bg-[rgba(12,18,34,0.72)] backdrop-blur-[2px]" aria-hidden />
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="modal-title"
        className={[
          "relative z-[1] flex max-h-[min(92vh,880px)] w-full flex-col overflow-hidden card shadow-lift rounded-lg",
          SIZE[size],
        ].join(" ")}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex shrink-0 items-start justify-between gap-4 border-b border-[var(--line)] bg-[var(--bg-elevated)] px-5 py-4 sm:px-6">
          <div className="min-w-0 flex-1">
            <h2
              id="modal-title"
              className="truncate font-display text-xl font-bold tracking-tight sm:text-2xl"
            >
              {title}
            </h2>
            {subtitle ? (
              <p className="mt-1 break-all text-sm leading-snug text-[var(--ink-mute)]">
                {subtitle}
              </p>
            ) : null}
          </div>
          <button
            type="button"
            className="shrink-0 px-2 py-1 text-sm font-semibold text-[var(--ink-mute)] hover:text-[var(--ink)] disabled:opacity-40"
            onClick={onClose}
            disabled={closeDisabled}
            aria-label="Close"
          >
            ✕
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain bg-[var(--bg-elevated)] px-5 py-5 sm:px-6">
          {children}
        </div>
        {footer ? (
          <div className="shrink-0 border-t border-[var(--line)] bg-[var(--bg-elevated)] px-5 py-4 sm:px-6">
            {footer}
          </div>
        ) : null}
      </div>
    </div>,
    document.body,
  );
}
