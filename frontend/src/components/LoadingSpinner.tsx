/**
 * The one loader used everywhere: a ring and a short label, centred in the space it is given.
 * `page` also fills most of the screen's height, so a whole-page load sits in the middle of the view.
 * It fades in after a moment, so a load that finishes quickly never flashes a spinner.
 */
export function LoadingSpinner({ label = "Loading…", page = false }: { label?: string; page?: boolean }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className={`loader-in flex w-full flex-col items-center justify-center gap-3 text-sm text-ink-mute ${
        page ? "min-h-[60vh]" : "py-6"
      }`}
    >
      <span className="h-8 w-8 animate-spin rounded-full border-[3px] border-line border-t-accent" />
      <span>{label}</span>
    </div>
  );
}
