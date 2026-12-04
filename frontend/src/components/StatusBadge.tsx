const STYLES: Record<string, string> = {
  valid: "text-ok bg-ok-soft",
  invalid: "text-bad bg-bad-soft",
  risky: "text-warn bg-warn-soft",
  unknown: "text-ink-mute bg-surface-soft",
  high: "text-ok bg-ok-soft",
  medium: "text-warn bg-warn-soft",
  low: "text-ink-mute bg-surface-soft",
  pending: "text-ink-mute bg-surface-soft",
  running: "text-info bg-info-soft",
  completed: "text-ok bg-ok-soft",
  failed: "text-bad bg-bad-soft",
  cancelled: "text-ink-mute bg-surface-soft",
  active: "text-ok bg-ok-soft",
  disabled: "text-bad bg-bad-soft",
};

export function StatusBadge({ status }: { status: string }) {
  const key = (status || "unknown").toLowerCase();
  const style = STYLES[key] || STYLES.unknown;
  return <span className={`badge ${style}`}>{key}</span>;
}
