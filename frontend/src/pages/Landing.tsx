import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { fetchPublicCatalog, type PublicCatalog } from "../api/credits";
import { getApiBase } from "../api/http";
import { LiveCheckDemo } from "../components/AuthShowcase";
import { Art } from "../components/Art";
import { LandingFooter } from "../components/LandingFooter";
import { LandingHeader } from "../components/LandingHeader";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { PricingPlans } from "../components/PricingPlans";

const NAV = [
  ["Features", "#features"],
  ["How it works", "#how-it-works"],
  ["Pricing", "#pricing"],
  ["API", "#api"],
  ["FAQ", "#faq"],
] as const;

const ROTATING = ["dead inboxes.", "typos.", "burner accounts.", "fake sign-ups."];

const BAND = [
  "Fewer bounces",
  "Cleaner lists",
  "Protect your sender reputation",
  "Every address, checked",
  "Nobody gets emailed",
  "Results you can explain",
];

const NUMBERS = [
  {
    value: 50000,
    label: "Addresses per upload",
    text: "Drop in a CSV or Excel file and get the whole list back, sorted.",
  },
  { value: 200, label: "Addresses per API call", text: "Verify straight from your sign-up form, CRM or backend." },
  {
    value: 8,
    label: "Checks on every address",
    text: "From the spelling to the mailbox itself, so every verdict is earned.",
  },
  { value: 0, label: "Emails sent to your list", text: "We hang up before a message is ever delivered." },
];

const FEATURES = [
  {
    title: "Mailbox check",
    text: "We ask the recipient's mail server whether the mailbox exists, without sending any email.",
  },
  {
    title: "Catch-all detection",
    text: "Spots domains that accept every address, so you know which results can't be confirmed.",
  },
  {
    title: "Disposable and role addresses",
    text: "Flags throwaway inboxes and shared addresses like info@ or sales@ that hurt engagement.",
  },
  {
    title: "Bulk lists",
    text: "Upload a CSV or Excel file with up to 50,000 addresses (1,000 on the free plan). Duplicates are free.",
  },
  {
    title: "Quality score",
    text: "Every address gets a 0–100 score and a plain-English reason, not just a yes or no.",
  },
  {
    title: "International addresses",
    text: "Handles domains and mailbox names in any language, such as josé@münchen.de.",
  },
];

const STEPS = [
  ["Add your emails", "Type one address, paste a few hundred, or upload a CSV or Excel file."],
  [
    "We check each one",
    "Syntax, domain, mail servers, mailbox, catch-all, disposable and role checks run in seconds.",
  ],
  ["Download clean lists", "Get valid, risky and invalid addresses in separate files, in Excel or CSV."],
];

const API_SAMPLE = `curl -X POST https://your-domain/api/v1/verify \\
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \\
  -d '{"email": "anna@brightlane.io"}'

{
  "email": "anna@brightlane.io",
  "status": "valid",
  "sub_status": "mailbox_accepted",
  "score": 96,
  "send_recommendation": "safe_to_send",
  "did_you_mean": null,
  ...
}`;

function faqs(refundUnknown: boolean) {
  return [
    [
      "Do you send emails to the addresses I check?",
      "No. We connect to the recipient's mail server and ask whether the mailbox exists, then hang up before any message is sent. The person never receives anything.",
    ],
    [
      "What do valid, risky, invalid and unknown mean?",
      "Valid addresses are safe to send to. Invalid ones will bounce. Risky ones may work but could hurt your sender reputation (for example catch-all domains, role addresses or disposable inboxes). Unknown means the mail server didn't give a clear answer.",
    ],
    [
      "Am I charged for unknown results?",
      refundUnknown
        ? "No. One check costs one credit, and credits for unknown results and duplicate addresses are given back automatically."
        : "One check costs one credit. Duplicate addresses in a list are free.",
    ],
    [
      "Do my credits expire?",
      "Pack credits never expire. Plan credits roll over while your plan is active and stay for 90 days after you cancel.",
    ],
    [
      "What happens to the lists I upload?",
      "No other customer can see them. You can open your files and results for 2 days, they are deleted from our servers after 7 days, and you can delete your account and all its data at any time.",
    ],
    [
      "Can I connect Vali-Mail to my own software?",
      "Yes. Create an API key in your account settings and check single addresses, batches or whole files from any language. Webhooks tell your system when a bulk job is done.",
    ],
    [
      "How do I upgrade?",
      "Sign up for free, then pick a plan or credit pack on the Pricing page in your account and send the request. Our team activates it for you.",
    ],
  ];
}

const reducedMotion = () =>
  typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** True once the element has scrolled into view (and stays true). */
function useShown<T extends Element>() {
  const ref = useRef<T>(null);
  const [shown, setShown] = useState(() => typeof IntersectionObserver === "undefined" || reducedMotion());
  useEffect(() => {
    const el = ref.current;
    if (shown || !el) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setShown(true);
          observer.disconnect();
        }
      },
      { threshold: 0.15, rootMargin: "0px 0px -8% 0px" }
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, [shown]);
  return [ref, shown] as const;
}

function Reveal({ children, className = "" }: { children: ReactNode; className?: string }) {
  const [ref, shown] = useShown<HTMLDivElement>();
  return (
    <div ref={ref} className={`reveal ${shown ? "is-shown" : ""} ${className}`}>
      {children}
    </div>
  );
}

/** Key words in a heading, set in the shimmering brand gradient. */
function Em({ children }: { children: ReactNode }) {
  return <span className="text-gradient">{children}</span>;
}

/** A four-point sparkle; several twinkle in turn around the hero. */
function Sparkle({ className, delay = 0 }: { className: string; delay?: number }) {
  return (
    <svg aria-hidden viewBox="0 0 24 24" className={`sparkle ${className}`} style={{ animationDelay: `${delay}s` }}>
      <path d="M12 0C12 7 17 12 24 12 17 12 12 17 12 24 12 17 7 12 0 12 7 12 12 7 12 0Z" fill="currentColor" />
    </svg>
  );
}

/** Counts up from 0 the first time it scrolls into view. */
function CountUp({ to }: { to: number }) {
  const [ref, shown] = useShown<HTMLSpanElement>();
  const [value, setValue] = useState(() => (reducedMotion() ? to : 0));
  useEffect(() => {
    if (!shown) return;
    if (reducedMotion()) return setValue(to);
    let frame = 0;
    const start = performance.now();
    const tick = (now: number) => {
      const p = Math.min(1, (now - start) / 1400);
      setValue(Math.round(to * (1 - Math.pow(1 - p, 3))));
      if (p < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [shown, to]);
  return <span ref={ref}>{value.toLocaleString("en-US")}</span>;
}

/** The hero's changing phrase, with a hand-drawn underline that redraws each time. */
function RotatingPhrase() {
  const [index, setIndex] = useState(0);
  useEffect(() => {
    if (reducedMotion()) return;
    const id = setInterval(() => setIndex((i) => (i + 1) % ROTATING.length), 2800);
    return () => clearInterval(id);
  }, []);
  return (
    <span className="relative inline-block whitespace-nowrap text-[var(--accent)]" aria-hidden="true">
      <span key={index} className="word-in">
        <span className="text-gradient">{ROTATING[index]}</span>
      </span>
      <svg
        key={`line-${index}`}
        className="scribble pointer-events-none absolute -bottom-1 left-0 h-[0.32em] w-[calc(100%-0.35em)] overflow-visible"
        viewBox="0 0 200 12"
        preserveAspectRatio="none"
      >
        <path
          d="M3 8.5C38 4.2 70 9.8 104 6.4S168 3.6 197 6.8"
          pathLength={1}
          fill="none"
          stroke="currentColor"
          strokeWidth="2.6"
          strokeLinecap="round"
          vectorEffect="non-scaling-stroke"
        />
      </svg>
    </span>
  );
}

/** A full-width band of phrases scrolling slowly, solid and gradient in turn. */
function PhraseBand() {
  const phrases = (copy: boolean) =>
    BAND.map((text, i) => (
      <span key={`${text}${copy ? "-copy" : ""}`} className="flex shrink-0 items-center gap-8 pr-8">
        <span
          className={`font-extrabold tracking-[-0.01em] ${i % 2 ? "text-gradient" : ""}`}
        >
          {text}
        </span>
        <span aria-hidden className="text-[0.6em] text-[var(--accent)]">
          ✳
        </span>
      </span>
    ));
  return (
    <div className="on-ink border-y border-[var(--line)] bg-[var(--ink)] py-6 text-[var(--bg)] sm:py-8">
      <div className="marquee" style={{ ["--marquee-duration" as string]: "48s" }}>
        <div className="marquee-track text-3xl sm:text-5xl">
          <p className="flex">{phrases(false)}</p>
          <div className="flex" aria-hidden="true">
            {phrases(true)}
          </div>
        </div>
      </div>
    </div>
  );
}

/** Public home page for visitors who are not signed in. */
/** Numbered accordion: one answer open at a time, opening and closing smoothly. */
function FaqList({ items }: { items: string[][] }) {
  const [open, setOpen] = useState<number | null>(0);
  return (
    <div className="border-t border-[var(--line)]">
      {items.map(([q, a], i) => {
        const isOpen = open === i;
        return (
          <div key={q} className="border-b border-[var(--line)]">
            <h3>
              <button
                type="button"
                id={`faq-q-${i}`}
                aria-expanded={isOpen}
                aria-controls={`faq-a-${i}`}
                onClick={() => setOpen(isOpen ? null : i)}
                className="group flex w-full items-baseline gap-4 py-6 text-left sm:gap-6"
              >
                <span
                  className={`w-7 shrink-0 text-sm font-semibold tabular-nums transition-colors duration-300 ${
                    isOpen ? "text-[var(--accent)]" : "text-[var(--ink-mute)] group-hover:text-[var(--ink)]"
                  }`}
                >
                  {String(i + 1).padStart(2, "0")}
                </span>
                <span className="flex-1 text-base font-semibold transition-transform duration-300 group-hover:translate-x-1 sm:text-lg">
                  {q}
                </span>
                <span
                  aria-hidden
                  className={`relative h-8 w-8 shrink-0 self-center !rounded-full border transition-all duration-300 ${
                    isOpen
                      ? "rotate-45 border-[var(--accent)] bg-[var(--accent)] text-[var(--bg)]"
                      : "border-[var(--line)] text-[var(--ink-soft)] group-hover:border-[var(--ink-mute)]"
                  }`}
                >
                  <span className="absolute left-1/2 top-1/2 h-[1.5px] w-3 -translate-x-1/2 -translate-y-1/2 bg-current" />
                  <span className="absolute left-1/2 top-1/2 h-3 w-[1.5px] -translate-x-1/2 -translate-y-1/2 bg-current" />
                </span>
              </button>
            </h3>
            <div
              id={`faq-a-${i}`}
              role="region"
              aria-labelledby={`faq-q-${i}`}
              aria-hidden={!isOpen}
              className={`grid transition-[grid-template-rows,opacity] duration-500 ease-[cubic-bezier(0.2,0.7,0.2,1)] motion-reduce:transition-none ${
                isOpen ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0"
              }`}
            >
              <div className="overflow-hidden">
                <p className="max-w-xl pb-7 pl-11 pr-12 leading-relaxed text-[var(--ink-soft)] sm:pl-[3.25rem]">{a}</p>
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function Landing() {
  const navigate = useNavigate();
  const [catalog, setCatalog] = useState<PublicCatalog | null>(null);
  const [catalogError, setCatalogError] = useState(false);
  const [statementRef, statementShown] = useShown<HTMLDivElement>();

  useEffect(() => {
    fetchPublicCatalog()
      .then(setCatalog)
      .catch(() => setCatalogError(true));
  }, []);

  const free = catalog?.plans.find((p) => p.id === "free");
  const contactEmail = catalog?.enterprise?.contact_email;

  return (
    <div className="landing min-h-screen overflow-x-clip bg-[var(--bg)] text-[var(--ink)]">
      <LandingHeader nav={NAV} />

      <main id="top">
        {/* Hero */}
        <section className="relative isolate mx-auto grid max-w-6xl items-center gap-14 px-4 pb-20 pt-16 sm:px-6 lg:grid-cols-[1.05fr_1fr] lg:pb-28 lg:pt-24">
          <span aria-hidden className="glow -left-40 -top-24 h-[34rem] w-[34rem]" />
          <span aria-hidden className="glow glow-b -right-32 top-24 h-[30rem] w-[30rem]" />
          <div className="relative">
            <Sparkle className="-left-6 top-14 hidden h-4 w-4 sm:block" />
            <Sparkle className="right-6 top-0 h-3 w-3" delay={1.2} />
            <Sparkle className="-bottom-6 left-1/2 h-2.5 w-2.5" delay={2.4} />
            <p className="page-eyebrow">Email verification</p>
            <h1 className="mt-4 text-5xl font-extrabold leading-[1.02] tracking-[-0.015em] sm:text-[4.25rem]">
              Stop emailing
              <br />
              <span className="sr-only">dead inboxes, typos, burner accounts and fake sign-ups.</span>
              <RotatingPhrase />
            </h1>
            <p className="mt-7 max-w-xl text-lg leading-relaxed text-[var(--ink-soft)]">
              Vali-Mail asks each recipient&apos;s mail server whether the mailbox is real, flags disposable, role and
              mistyped addresses, and sorts your list into valid, risky and invalid. Nobody on your list receives a
              thing.
            </p>
            <div className="mt-9 flex flex-wrap items-center gap-3">
              <Link to="/register" className="btn-primary">
                Create a free account
              </Link>
              <a href="#pricing" className="btn-secondary">
                See pricing
              </a>
            </div>
            <p className="mt-4 text-sm text-[var(--ink-mute)]">
              {free && free.monthly_credits > 0
                ? `Free plan: ${free.monthly_credits.toLocaleString()} checks every month. No card needed.`
                : "Start free. No card needed."}
            </p>
          </div>

          <div className="relative">
            <p className="mb-3 hidden items-end gap-2 pl-2 text-lg font-medium italic text-[var(--ink-soft)] lg:flex">
              what happens to every address
              <svg aria-hidden viewBox="0 0 60 40" className="h-8 w-12 text-[var(--accent)]" fill="none">
                <path
                  d="M4 6c14 1 30 6 38 16 3 4 5 8 6 12"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                />
                <path d="M41 29l7 7 4-9" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </p>
            <LiveCheckDemo />
          </div>
        </section>

        <PhraseBand />

        {/* Why it matters */}
        <section className="relative mx-auto max-w-6xl px-4 py-20 sm:px-6 sm:py-28">
          <Art name="scale" className="absolute right-4 top-14 hidden w-[23rem] lg:block xl:w-[25rem]" />
          <div ref={statementRef} className={`reveal ${statementShown ? "is-shown" : ""} max-w-4xl`}>
            <p className="page-eyebrow">Why it matters</p>
            <h2 className="mt-4 text-4xl font-extrabold leading-[1.06] tracking-[-0.015em] sm:text-6xl">
              Bounces are expensive.
              <br />
              Checking is <span className="marker">cheap.</span>
            </h2>
            <p className="mt-7 max-w-2xl text-lg leading-relaxed text-[var(--ink-soft)]">
              Mail providers watch your bounce rate. Send to too many dead addresses and your next campaign lands in
              spam, or your email provider pauses your account. Checking an address costs a fraction of a cent.
            </p>
          </div>
          <Reveal className="mt-16">
            {/* One rail across the row (wide screens); each stat sits on a dot */}
            <div className="relative hidden h-px lg:block">
              <span className="draw-line absolute inset-0 bg-[var(--line)]" />
            </div>
            <div className="grid grid-cols-2 gap-x-6 gap-y-8 lg:grid-cols-4 lg:gap-x-0 lg:gap-y-0">
              {NUMBERS.map((n, i) => (
                <div
                  key={n.label}
                  className={`group relative border-t border-[var(--line)] pb-4 pt-8 lg:border-t-0 lg:px-8 lg:first:pl-0 ${
                    i ? "lg:border-l" : ""
                  }`}
                >
                  <span
                    aria-hidden
                    className={`line-dot absolute -top-[4.5px] left-0 h-2 w-2 rounded-full bg-[var(--accent)] ${i ? "lg:left-8" : ""}`}
                    style={{ transitionDelay: `${0.5 + i * 0.22}s` }}
                  />
                  <p className="text-xs font-semibold tabular-nums tracking-[0.18em] text-[var(--accent)]">
                    {String(i + 1).padStart(2, "0")}
                  </p>
                  <p className="mt-3 text-4xl font-extrabold tabular-nums tracking-[-0.02em] transition-transform duration-300 group-hover:-translate-y-0.5 sm:text-5xl lg:text-6xl">
                    <span className={i === NUMBERS.length - 1 ? "text-gradient" : ""}>
                      <CountUp to={n.value} />
                    </span>
                  </p>
                  <p className="mt-3 text-xs font-semibold uppercase leading-relaxed tracking-[0.16em]">{n.label}</p>
                  <p className="mt-2 max-w-[15rem] text-sm leading-relaxed text-[var(--ink-mute)]">{n.text}</p>
                </div>
              ))}
            </div>
          </Reveal>
        </section>

        {/* Features */}
        <section id="features" className="border-y border-[var(--line)] bg-[var(--bg-soft)] py-20 sm:py-24">
          <div className="mx-auto max-w-6xl px-4 sm:px-6">
            <Reveal className="grid items-center gap-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,26rem)]">
              <div>
                <p className="page-eyebrow">Features</p>
                <h2 className="mt-3 text-3xl font-extrabold leading-[1.1] tracking-[-0.01em] sm:text-[2.75rem]">
                  Every check a clean list <Em>needs</Em>
                </h2>
                <p className="mt-5 max-w-xl text-lg leading-relaxed text-[var(--ink-soft)]">
                  Drop a list in and every address runs the same checks, from the spelling to the mailbox itself. The
                  keepers come out sorted, and the duds go straight in the bin.
                </p>
              </div>
              <Art name="machine" className="mx-auto w-full max-w-sm lg:max-w-none" />
            </Reveal>
            <Reveal className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
              {FEATURES.map((f, i) => (
                <article
                  key={f.title}
                  className="card p-6 transition duration-300 hover:-translate-y-0.5 hover:shadow-lift"
                >
                  <span className="font-mono text-xs text-[var(--accent)]">{String(i + 1).padStart(2, "0")}</span>
                  <h3 className="mt-3 text-lg font-semibold">{f.title}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-[var(--ink-soft)]">{f.text}</p>
                </article>
              ))}
            </Reveal>
          </div>
        </section>

        {/* How it works */}
        <section id="how-it-works" className="mx-auto max-w-6xl px-4 py-20 sm:px-6 sm:py-24">
          <div className="grid gap-12 lg:grid-cols-[minmax(0,1fr)_minmax(0,32rem)] lg:gap-0">
            <div className="flex flex-col">
              <Reveal>
                <p className="page-eyebrow">How it works</p>
                <h2 className="mt-3 text-3xl font-extrabold leading-[1.1] tracking-[-0.01em] sm:text-[2.75rem]">
                  Clean a list in <Em>three</Em> steps
                </h2>
              </Reveal>
              {/* On large screens each step sits beside its part of the drawing on the right. */}
              <Reveal className="mt-12 flex flex-1 flex-col">
                <ol className="flex flex-1 flex-col gap-12 lg:justify-around lg:gap-8">
                  {STEPS.map(([title, text], i) => (
                    <li key={title}>
                      <span className="text-sm font-semibold tabular-nums text-[var(--accent)]">
                        {String(i + 1).padStart(2, "0")}
                      </span>
                      <div className="mt-1 flex items-center gap-6">
                        <h3 className="text-2xl font-bold tracking-tight sm:text-3xl lg:whitespace-nowrap">{title}</h3>
                        <div className="relative hidden h-px flex-1 lg:block">
                          <span
                            className="draw-line absolute inset-0 bg-[color:color-mix(in_srgb,var(--accent)_30%,transparent)]"
                            style={{ transitionDelay: `${i * 0.25 + 0.4}s` }}
                          />
                          <span
                            className="line-dot absolute -right-1 -top-[3.5px] h-2 w-2 rounded-full bg-[color:color-mix(in_srgb,var(--accent)_40%,transparent)]"
                            style={{ transitionDelay: `${i * 0.25 + 1.35}s` }}
                          />
                        </div>
                      </div>
                      <div className="mt-4 flex flex-col gap-4 md:flex-row md:items-start md:gap-8">
                        <div className="relative mt-3 h-px shrink-0 md:w-2/5">
                          <span
                            className="draw-line absolute inset-0 bg-[var(--accent)]"
                            style={{ transitionDelay: `${i * 0.25}s` }}
                          />
                          <span
                            className="line-dot absolute -right-1 -top-[3.5px] h-2 w-2 rounded-full bg-[var(--accent)]"
                            style={{ transitionDelay: `${i * 0.25 + 0.95}s` }}
                          />
                        </div>
                        <p className="max-w-sm leading-relaxed text-[var(--ink-soft)]">{text}</p>
                      </div>
                    </li>
                  ))}
                </ol>
              </Reveal>
            </div>
            <Reveal className="lg:pl-6">
              <Art name="workflow" className="mx-auto w-full max-w-sm lg:max-w-none" />
            </Reveal>
          </div>
        </section>

        {/* Pricing */}
        <section id="pricing" className="border-y border-[var(--line)] bg-[var(--bg-soft)] py-20 sm:py-24">
          <div className="mx-auto max-w-6xl space-y-8 px-4 sm:px-6">
            <Reveal>
              <p className="page-eyebrow">Pricing</p>
              <h2 className="mt-3 text-3xl font-extrabold leading-[1.1] tracking-[-0.01em] sm:text-[2.75rem]">
                Pay for checks, not for <Em>guesses</Em>
              </h2>
              <p className="mt-3 max-w-2xl text-[var(--ink-soft)]">
                Subscribe for the lowest price per check, or buy a one-time pack that never expires.
                {catalog?.refund_unknown ? " Unknown results are never charged." : ""}
              </p>
            </Reveal>
            {catalog ? (
              <PricingPlans
                plans={catalog.plans}
                packs={catalog.packs}
                enterprise={catalog.enterprise}
                comparisonRows={catalog.comparison_rows}
                onContactSales={(plan) => {
                  if (!plan && contactEmail) {
                    window.location.href = `mailto:${contactEmail}?subject=${encodeURIComponent("Vali-Mail Enterprise plan")}`;
                  } else {
                    navigate("/register");
                  }
                }}
              />
            ) : catalogError ? (
              <p className="alert alert-warning">
                Prices could not be loaded right now.{" "}
                <Link to="/register" className="underline">
                  Create a free account
                </Link>{" "}
                to see every plan.
              </p>
            ) : (
              <LoadingSpinner label="Loading prices…" />
            )}
          </div>
        </section>

        {/* API */}
        <section id="api" className="mx-auto grid max-w-6xl items-center gap-10 px-4 py-20 sm:px-6 sm:py-24 lg:grid-cols-2">
          <Reveal>
            <p className="page-eyebrow">Developer API</p>
            <h2 className="mt-3 text-3xl font-extrabold leading-[1.1] tracking-[-0.01em] sm:text-[2.75rem]">
              Verify at sign-up, in your CRM, <Em>anywhere</Em>
            </h2>
            <p className="mt-4 text-[var(--ink-soft)]">
              A simple REST API with API keys. Check one address in real time, up to 200 in one request, or upload
              whole files and get a webhook when they&apos;re done.
            </p>
            <ul className="mt-6 space-y-2 text-sm text-[var(--ink-soft)]">
              <li>• Same checks and credits as the web app</li>
              <li>• Clear status, sub-status, score and reason for every address</li>
              <li>• Download results by status, in Excel or CSV</li>
            </ul>
            <a href={`${getApiBase()}/docs`} className="btn-secondary mt-8 inline-flex" target="_blank" rel="noreferrer">
              Read the API reference
            </a>
          </Reveal>
          <Reveal>
            <pre className="overflow-x-auto rounded-[var(--radius-lg)] bg-[var(--code-bg)] p-5 text-sm leading-relaxed text-[var(--code-fg)] ring-1 ring-[var(--line)]">
              {API_SAMPLE}
            </pre>
          </Reveal>
        </section>

        {/* Trust */}
        <section className="border-y border-[var(--line)] bg-[var(--bg-soft)] py-20 sm:py-24">
          <div className="mx-auto max-w-6xl px-4 sm:px-6">
            <Reveal className="grid items-center gap-10 lg:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]">
              <Art name="shield" className="order-last mx-auto w-full max-w-sm lg:order-none lg:max-w-none" />
              <div>
                <p className="page-eyebrow">Privacy and security</p>
                <h2 className="mt-3 text-3xl font-extrabold leading-[1.1] tracking-[-0.01em] sm:text-[2.75rem]">
                  Your lists stay <Em>yours</Em>
                </h2>
                <p className="mt-5 max-w-xl text-lg leading-relaxed text-[var(--ink-soft)]">
                  What you upload is checked for you and nobody else. It travels encrypted, stays in your account, and
                  is deleted on a schedule.
                </p>
              </div>
            </Reveal>
            <Reveal className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
              {[
                ["Private by default", "Each account sees only its own lists and results."],
                ["Encrypted connections", "All traffic uses modern TLS, including post-quantum key exchange."],
                ["Automatic deletion", "Uploaded files and results stay for 2 days and are deleted from our servers after 7."],
                ["No emails sent", "Checks never deliver a message to the people on your list."],
              ].map(([title, text]) => (
                <div key={title} className="card p-6">
                  <h3 className="font-semibold">{title}</h3>
                  <p className="mt-2 text-sm text-[var(--ink-soft)]">{text}</p>
                </div>
              ))}
            </Reveal>
          </div>
        </section>

        {/* FAQ */}
        <section
          id="faq"
          className="mx-auto grid max-w-6xl gap-12 px-4 py-20 sm:px-6 sm:py-28 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:gap-20"
        >
          <Reveal className="relative lg:sticky lg:top-28 lg:self-start">
            <div className="relative">
              <p className="page-eyebrow">FAQ</p>
              <h2 className="mt-3 text-4xl font-extrabold tracking-[-0.01em] sm:text-5xl">
                Questions people <Em>ask</Em>
              </h2>
              <p className="mt-5 max-w-sm text-[var(--ink-soft)]">
                Straight answers on how checks work, what they cost and what happens to your data.
              </p>

              <div className="mt-10 max-w-sm rounded-[var(--radius-lg)] border border-dashed border-[color:color-mix(in_srgb,var(--ink-mute)_40%,transparent)] p-6">
                <p className="text-xl font-bold tracking-tight">Still curious?</p>
                <p className="mt-1 text-sm text-[var(--ink-soft)]">
                  {contactEmail ? "Send us a note and we'll help." : "Try it on your own list. The first checks are free."}
                </p>
                <div className="mt-5 flex flex-wrap gap-2">
                  {contactEmail ? (
                    <a href={`mailto:${contactEmail}`} className="btn-primary">
                      Email us
                    </a>
                  ) : (
                    <Link to="/register" className="btn-primary">
                      Start free
                    </Link>
                  )}
                  <a href={`${getApiBase()}/docs`} className="btn-secondary" target="_blank" rel="noreferrer">
                    API reference
                  </a>
                </div>
              </div>
              <Art name="inspect" className="mt-10 hidden w-80 lg:block" />
            </div>
          </Reveal>

          <Reveal>
            <FaqList items={faqs(catalog?.refund_unknown ?? true)} />
          </Reveal>
        </section>

        {/* Call to action */}
        <section className="mx-auto max-w-6xl px-4 pb-24 sm:px-6">
          <Reveal className="on-ink relative overflow-hidden rounded-[var(--radius-xl)] bg-[var(--ink)] px-8 py-14 text-[var(--bg)] sm:px-14 sm:py-16">
            <Art name="bouncer" inverse className="absolute -bottom-2 right-4 hidden w-[20rem] md:block lg:right-10 lg:w-[23rem]" />
            <h2 className="relative max-w-2xl text-4xl font-extrabold leading-[1.08] tracking-[-0.01em] sm:text-5xl">
              Your list is only as good as its <Em>worst address.</Em>
            </h2>
            <p className="relative mt-5 max-w-xl text-lg opacity-75">Check it before your next send. The first checks are on us.</p>
            <Link to="/register" className="btn-primary relative mt-9 inline-flex">
              Start free
            </Link>
          </Reveal>
        </section>
      </main>

      <LandingFooter contactEmail={contactEmail} />
    </div>
  );
}
