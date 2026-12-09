import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { checkHealth, subscribeNewsletter } from "../api/client";
import { ApiError, getApiBase } from "../api/http";
import { Logo } from "./Logo";

// Placeholder details: replace them with your real ones before launch.
const PLACEHOLDER_EMAIL = "hello@vali-mail.example";
const SOCIAL = [
  ["X", "#"],
  ["LinkedIn", "#"],
  ["GitHub", "#"],
] as const;

/** Small live status line from the API's /health endpoint. */
function Status() {
  const [status, setStatus] = useState<
    "healthy" | "degraded" | "unreachable" | null
  >(null);
  useEffect(() => {
    let alive = true;
    checkHealth()
      .then(
        (h) =>
          alive && setStatus(h.status === "healthy" ? "healthy" : "degraded"),
      )
      .catch(() => alive && setStatus("unreachable"));
    return () => {
      alive = false;
    };
  }, []);
  if (!status) return null;
  const [label, color] = {
    healthy: ["All systems normal", "#22a06b"],
    degraded: ["Some services degraded", "#d97706"],
    unreachable: ["Status unavailable", "var(--ink-mute)"],
  }[status];
  return (
    <span className="inline-flex items-center">
      <span aria-hidden className="mx-2">
        ·
      </span>
      <span
        className="mr-1.5 h-1.5 w-1.5 rounded-full"
        style={{ background: color }}
      />
      {label}
    </span>
  );
}

/** Newsletter sign-up. Addresses are saved now; the welcome email goes out once a mail provider is set. */
function Newsletter() {
  const [email, setEmail] = useState("");
  const [state, setState] = useState<"idle" | "sending" | "done" | "error">(
    "idle",
  );
  const [message, setMessage] = useState("");

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setState("sending");
    try {
      setMessage(await subscribeNewsletter(email.trim()));
      setState("done");
    } catch (err) {
      setMessage(
        err instanceof ApiError && err.status === 422
          ? "That doesn't look like an email address."
          : err instanceof Error
            ? err.message
            : "Something went wrong. Please try again.",
      );
      setState("error");
    }
  };

  return (
    <div className="flex flex-col gap-6 border-b border-[var(--line)] py-10 md:flex-row md:items-center md:justify-between">
      <div className="max-w-md">
        <h2 className="text-xl font-bold tracking-tight">
          The occasional{" "}
          <span className="text-gradient">letter</span>
        </h2>
        <p className="mt-1.5 text-sm leading-relaxed text-[var(--ink-soft)]">
          Product news and list-cleaning tips, a few times a year. No spam,
          leave whenever you like.
        </p>
      </div>

      <div className="w-full md:w-[26rem]">
        {state === "done" ? (
          <div className="word-in">
            <p
              role="status"
              className="flex items-center gap-3 py-2 text-sm font-medium"
            >
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[var(--accent)] text-[var(--bg)]">
                <svg
                  viewBox="0 0 16 16"
                  className="h-3.5 w-3.5"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  aria-hidden
                >
                  <path
                    d="M3.5 8.5l3 3 6-7"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>
              </span>
              {message}
            </p>
          </div>
        ) : (
          <form onSubmit={submit}>
            <div className="flex gap-2">
              <label htmlFor="newsletter-email" className="sr-only">
                Email address
              </label>
              <input
                id="newsletter-email"
                type="email"
                required
                maxLength={254}
                autoComplete="email"
                placeholder="you@company.com"
                value={email}
                onChange={(e) => {
                  setEmail(e.target.value);
                  if (state === "error") setState("idle");
                }}
                aria-invalid={state === "error" || undefined}
                aria-describedby="newsletter-note"
                className="input min-w-0 flex-1"
              />
              <button
                type="submit"
                className="btn-primary group shrink-0"
                disabled={state === "sending"}
              >
                {state === "sending" ? (
                  "Subscribing…"
                ) : (
                  <>
                    Subscribe
                    <span
                      aria-hidden
                      className="transition-transform duration-200 group-hover:translate-x-0.5"
                    >
                      →
                    </span>
                  </>
                )}
              </button>
            </div>
            <p
              id="newsletter-note"
              aria-live="polite"
              className={`mt-2 text-xs ${state === "error" ? "text-[var(--bad)]" : "text-[var(--ink-mute)]"}`}
            >
              {state === "error"
                ? message
                : "We only use your address for this letter."}
            </p>
          </form>
        )}
      </div>
    </div>
  );
}

/** Landing-page footer: newsletter, brand, three short link lists and one quiet bottom line. */
export function LandingFooter({
  contactEmail,
}: {
  contactEmail?: string | null;
}) {
  const docs = `${getApiBase()}/docs`;
  const email = contactEmail || PLACEHOLDER_EMAIL;
  const columns: [string, [string, string][]][] = [
    [
      "Product",
      [
        ["Features", "#features"],
        ["Pricing", "#pricing"],
        ["FAQ", "#faq"],
      ],
    ],
    [
      "Developers",
      [
        ["API reference", docs],
        ["Quick start", "#api"],
        ["Webhooks", docs],
      ],
    ],
    [
      "Company",
      [
        ["Contact", `mailto:${email}`],
        ["Privacy", "#"],
        ["Terms", "#"],
      ],
    ],
  ];
  const link =
    "text-[var(--ink-soft)] transition-colors hover:text-[var(--ink)]";

  return (
    <footer className="border-t border-[var(--line)]">
      <div className="mx-auto max-w-6xl px-4 sm:px-6">
        <Newsletter />
        <div className="flex flex-col gap-10 py-12 md:flex-row md:justify-between">
          <div className="max-w-xs">
            <a href="#top" className="inline-flex items-center gap-2">
              <Logo className="h-7 w-7" />
              <span className="font-bold tracking-tight">Vali-Mail</span>
            </a>
            <p className="mt-4 text-sm leading-relaxed text-[var(--ink-soft)]">
              Email verification that asks the mail server,{" "}
              <span className="whitespace-nowrap font-medium italic text-[var(--ink)]">
                not a guess.
              </span>
            </p>
            <a
              href={`mailto:${email}`}
              className="mt-4 inline-block text-sm text-[var(--ink)] underline decoration-[var(--line)] underline-offset-4 transition-colors hover:decoration-[var(--accent)]"
            >
              {email}
            </a>
          </div>

          <div className="grid grid-cols-3 gap-8 text-sm sm:gap-16">
            {columns.map(([title, links]) => (
              <nav key={title} aria-label={title}>
                <p className="font-medium text-[var(--ink)]">{title}</p>
                <ul className="mt-3 space-y-2">
                  {links.map(([label, href]) => (
                    <li key={label}>
                      <a
                        href={href}
                        {...(href.startsWith("http")
                          ? { target: "_blank", rel: "noreferrer" }
                          : {})}
                        className={link}
                      >
                        {label}
                      </a>
                    </li>
                  ))}
                </ul>
              </nav>
            ))}
          </div>
        </div>

        <div className="flex flex-col gap-3 border-t border-[var(--line)] py-5 text-xs text-[var(--ink-mute)] sm:flex-row sm:items-center sm:justify-between">
          <p className="flex flex-wrap items-center">
            © {new Date().getFullYear()} Vali-Mail
            <Status />
          </p>
          <div className="flex items-center gap-4">
            {SOCIAL.map(([label, href]) => (
              <a
                key={label}
                href={href}
                className="transition-colors hover:text-[var(--ink)]"
              >
                {label}
              </a>
            ))}
            <Link
              to="/login"
              className="transition-colors hover:text-[var(--ink)]"
            >
              Sign in
            </Link>
            <a
              href="#top"
              className="transition-colors hover:text-[var(--ink)]"
            >
              Back to top ↑
            </a>
          </div>
        </div>
      </div>
    </footer>
  );
}
