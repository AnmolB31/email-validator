import { useEffect, useState } from "react";

type Tone = "ok" | "bad" | "warn" | "dim" | undefined;
type Line = { step: string; text: string; tone?: Tone; ms?: number };
type Run = {
  email: string;
  lines: Line[];
  verdict: { label: "VALID" | "RISKY" | "INVALID"; tone: Tone; text: string };
};

// What a check really looks like, shortened. Domains are made up; the mail
// servers and replies are what Google, Microsoft and Postfix actually send.
const RUNS: Run[] = [
  {
    email: "anna@brightlane.io",
    lines: [
      { step: "syntax", text: "ok", ms: 1 },
      { step: "mx", text: "aspmx.l.google.com", ms: 34 },
      { step: "connect", text: "220 mx.google.com ESMTP", ms: 121 },
      { step: "rcpt", text: "250 2.1.5 OK", tone: "ok", ms: 88 },
      { step: "catch-all", text: "random address rejected", ms: 79 },
    ],
    verdict: { label: "VALID", tone: "ok", text: "score 96 · safe to send" },
  },
  {
    email: "d.okafor@pinecrest.co",
    lines: [
      { step: "syntax", text: "ok", ms: 1 },
      { step: "mx", text: "pinecrest-co.mail.protection.outlook.com", ms: 41 },
      { step: "connect", text: "220 Microsoft ESMTP MAIL Service ready", ms: 163 },
      { step: "rcpt", text: "550 5.5.0 mailbox unavailable", tone: "bad", ms: 102 },
    ],
    verdict: { label: "INVALID", tone: "bad", text: "mailbox does not exist" },
  },
  {
    email: "mark@gmial.com",
    lines: [
      { step: "syntax", text: "ok", ms: 1 },
      { step: "typo", text: "gmial.com looks like gmail.com", tone: "warn", ms: 2 },
      { step: "smtp", text: "skipped", tone: "dim" },
    ],
    verdict: { label: "RISKY", tone: "warn", text: "did you mean mark@gmail.com?" },
  },
  {
    email: "tom@fenwick.studio",
    lines: [
      { step: "syntax", text: "ok", ms: 1 },
      { step: "mx", text: "mail.fenwick.studio", ms: 29 },
      { step: "connect", text: "220 mail.fenwick.studio ESMTP Postfix", ms: 147 },
      { step: "rcpt", text: "250 2.1.5 Ok", tone: "ok", ms: 64 },
      { step: "catch-all", text: "random address accepted too", tone: "warn", ms: 58 },
    ],
    verdict: { label: "RISKY", tone: "warn", text: "accept-all domain · can't confirm" },
  },
  {
    email: "jon.k@mailinator.com",
    lines: [
      { step: "syntax", text: "ok", ms: 1 },
      { step: "domain", text: "on the disposable list", tone: "warn", ms: 1 },
      { step: "smtp", text: "skipped", tone: "dim" },
    ],
    verdict: { label: "RISKY", tone: "warn", text: "throwaway inbox · do not send" },
  },
];

// Fixed colours: the terminal is dark in both themes
const COLOR: Record<string, string> = {
  ok: "#5fd49b",
  bad: "#ff7d8c",
  warn: "#f2c46d",
  dim: "rgba(232,238,245,0.38)",
};
const SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏";

const reducedMotion = () =>
  typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

type Phase = "typing" | "running" | "done";

/** A real-looking verification log: the address types in, each step answers, then the verdict. */
export function LiveCheckDemo() {
  const still = reducedMotion();
  const [index, setIndex] = useState(0);
  const [typed, setTyped] = useState(still ? RUNS[0].email.length : 0);
  const [shown, setShown] = useState(still ? RUNS[0].lines.length : 0);
  const [phase, setPhase] = useState<Phase>(still ? "done" : "typing");
  const [frame, setFrame] = useState(0);

  useEffect(() => {
    if (still) return;
    let alive = true;
    const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));
    (async () => {
      for (let i = 0; alive; i = (i + 1) % RUNS.length) {
        const run = RUNS[i];
        setIndex(i);
        setTyped(0);
        setShown(0);
        setPhase("typing");
        await wait(500);
        for (let c = 1; c <= run.email.length && alive; c++) {
          setTyped(c);
          await wait(35 + Math.random() * 55);
        }
        await wait(260); // "Enter"
        if (!alive) return;
        setPhase("running");
        for (let k = 1; k <= run.lines.length && alive; k++) {
          // Network steps take visibly longer than local ones
          await wait(Math.min(700, Math.max(160, (run.lines[k - 1].ms ?? 0) * 3.2)));
          setShown(k);
        }
        if (!alive) return;
        setPhase("done");
        await wait(3200);
      }
    })();
    return () => {
      alive = false;
    };
  }, [still]);

  useEffect(() => {
    if (phase !== "running") return;
    const id = setInterval(() => setFrame((f) => (f + 1) % SPINNER.length), 80);
    return () => clearInterval(id);
  }, [phase]);

  const run = RUNS[index];
  const total = run.lines.slice(0, shown).reduce((sum, l) => sum + (l.ms ?? 0), 0);

  return (
    <figure aria-hidden="true">
      <div
        className="overflow-hidden rounded-[var(--radius-lg)] font-mono text-[12.5px] leading-[1.7] shadow-lift ring-1 ring-[var(--line)]"
        style={{ background: "var(--code-bg)", color: "var(--code-fg)" }}
      >
        <div className="flex items-center gap-1.5 border-b border-white/[0.07] px-4 py-2.5">
          <span className="h-2.5 w-2.5 rounded-full bg-white/15" />
          <span className="h-2.5 w-2.5 rounded-full bg-white/15" />
          <span className="h-2.5 w-2.5 rounded-full bg-white/15" />
          <span className="ml-3 text-[11px]" style={{ color: COLOR.dim }}>
            vali-mail · mailbox check
          </span>
        </div>

        <div className="h-[218px] px-4 py-3">
          <p className="truncate">
            <span style={{ color: COLOR.ok }}>›</span> {run.email.slice(0, typed)}
            {phase === "typing" ? <span className="auth-caret" style={{ background: "var(--code-fg)" }} /> : null}
          </p>

          {run.lines.slice(0, shown).map((line) => (
            <p key={line.step} className="flex gap-3">
              <span className="w-[4.8rem] shrink-0" style={{ color: COLOR.dim }}>
                {line.step}
              </span>
              <span className="min-w-0 flex-1 truncate" style={{ color: line.tone ? COLOR[line.tone] : undefined }}>
                {line.text}
              </span>
              <span className="shrink-0 tabular-nums" style={{ color: COLOR.dim }}>
                {line.ms !== undefined ? `${line.ms}ms` : ""}
              </span>
            </p>
          ))}

          {phase === "running" && shown < run.lines.length ? (
            <p className="flex gap-3" style={{ color: COLOR.dim }}>
              <span className="w-[4.8rem] shrink-0">{run.lines[shown].step}</span>
              <span>{SPINNER[frame]}</span>
            </p>
          ) : null}

          {phase === "done" ? (
            <p className="mt-2 flex gap-3 border-t border-white/[0.07] pt-2">
              <span className="w-[4.8rem] shrink-0 font-semibold" style={{ color: COLOR[run.verdict.tone ?? "ok"] }}>
                {run.verdict.label}
              </span>
              <span className="min-w-0 flex-1 truncate">{run.verdict.text}</span>
              <span className="shrink-0 tabular-nums" style={{ color: COLOR.dim }}>
                {total}ms
              </span>
            </p>
          ) : null}
        </div>
      </div>
      <figcaption className="mt-3 text-xs text-ink-mute">
        A real check, shortened. We stop before the message is sent, so nobody receives anything.
      </figcaption>
    </figure>
  );
}

const MARQUEE = [
  "Syntax check",
  "Domain & DNS",
  "MX records",
  "Mailbox check (SMTP)",
  "Catch-all detection",
  "Disposable inboxes",
  "Role addresses",
  "Typo suggestions",
  "International addresses",
  "Quality score 0–100",
  "Bulk CSV & Excel",
  "REST API & webhooks",
];

/** Every check Vali-Mail runs, scrolling slowly; pauses on hover. */
export function ChecksMarquee() {
  const item = (text: string, key: string) => (
    <span key={key} className="flex shrink-0 items-center gap-3 pr-3 text-sm font-medium text-[var(--ink-soft)]">
      {text}
      <span aria-hidden className="h-1 w-1 rounded-full bg-[var(--accent)]" />
    </span>
  );
  return (
    <div className="auth-marquee">
      <div className="auth-marquee-track">
        <ul className="flex" aria-label="Checks Vali-Mail runs">
          {MARQUEE.map((t) => (
            <li key={t}>{item(t, t)}</li>
          ))}
        </ul>
        {/* Second copy makes the loop seamless; screen readers skip it */}
        <div className="flex" aria-hidden="true">
          {MARQUEE.map((t) => item(t, `${t}-copy`))}
        </div>
      </div>
    </div>
  );
}
