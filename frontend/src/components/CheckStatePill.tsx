import type { CheckState } from "../api/services";

type Tone = "ok" | "warn" | "bad" | "mute";

const STATES: Record<CheckState, { tone: Tone; text: string }> = {
  pass: { tone: "ok", text: "Pass" },
  found: { tone: "ok", text: "Found" },
  enforced: { tone: "ok", text: "Enforced" },
  warning: { tone: "warn", text: "Weak" },
  monitoring: { tone: "warn", text: "Monitor only" },
  not_found: { tone: "warn", text: "Not found" },
  missing: { tone: "bad", text: "Missing" },
  invalid: { tone: "bad", text: "Invalid" },
  broken: { tone: "bad", text: "Broken" },
  null_mx: { tone: "bad", text: "No mail" },
  invalid_selector: { tone: "bad", text: "Bad selector" },
  unknown: { tone: "mute", text: "Couldn't check" },
};

const TONE_CLASSES: Record<Tone, string> = {
  ok: "bg-ok-soft text-ok ring-ok-soft",
  warn: "bg-warn-soft text-warn ring-warn-soft",
  bad: "bg-bad-soft text-bad ring-bad-soft",
  mute: "bg-surface-soft text-ink-soft ring-line",
};

/** Status pill that distinguishes "missing" from "lookup failed". */
export function CheckStatePill({
  label,
  state,
  ok,
}: {
  label: string;
  state?: CheckState;
  /** Fallback for older responses without `state` */
  ok?: boolean;
}) {
  const info = state ? STATES[state] : ok ? STATES.pass : STATES.missing;
  return (
    <span
      className={`inline-flex rounded-full px-2.5 py-1 text-xs font-semibold ring-1 ${TONE_CLASSES[info.tone]}`}
    >
      {label}: {info.text}
    </span>
  );
}
