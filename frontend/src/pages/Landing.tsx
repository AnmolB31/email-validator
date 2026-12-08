import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { fetchPublicCatalog, type PublicCatalog } from "../api/credits";
import { getApiBase } from "../api/http";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { Logo } from "../components/Logo";
import { PricingPlans } from "../components/PricingPlans";
import { ThemeToggle } from "../components/ThemeToggle";

const NAV = [
  ["Features", "#features"],
  ["How it works", "#how-it-works"],
  ["Pricing", "#pricing"],
  ["API", "#api"],
  ["FAQ", "#faq"],
] as const;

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

const SAMPLE = [
  ["anna.schmidt@company.com", "Valid", "var(--ok)", "Mailbox exists"],
  ["nobody@company.com", "Invalid", "var(--bad)", "Mailbox does not exist"],
  ["sales@startup.io", "Risky", "var(--warn)", "Shared role address"],
  ["jon@mailinator.com", "Risky", "var(--warn)", "Disposable inbox"],
  ["mark@gmial.com", "Risky", "var(--warn)", "Did you mean mark@gmail.com?"],
] as const;

const API_SAMPLE = `curl -X POST https://your-domain/api/v1/verify \\
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \\
  -d '{"email": "anna.schmidt@company.com"}'

{
  "email": "anna.schmidt@company.com",
  "status": "valid",
  "sub_status": "mailbox_accepted",
  "score": 95,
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
      "Only your account can see them. Uploaded files and results are deleted automatically after a while, and you can delete your account and all its data at any time.",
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

/** Public home page for visitors who are not signed in. */
export function Landing() {
  const navigate = useNavigate();
  const [catalog, setCatalog] = useState<PublicCatalog | null>(null);
  const [catalogError, setCatalogError] = useState(false);

  useEffect(() => {
    fetchPublicCatalog()
      .then(setCatalog)
      .catch(() => setCatalogError(true));
  }, []);

  const free = catalog?.plans.find((p) => p.id === "free");
  const contactEmail = catalog?.enterprise?.contact_email;

  return (
    <div className="min-h-screen bg-[var(--bg)] text-[var(--ink)]">
      <header className="sticky top-0 z-30 border-b border-[var(--line)] bg-[var(--header-bg)] backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <a href="#top" className="flex items-center gap-2">
            <Logo className="h-8 w-8" />
            <span className="text-lg font-bold tracking-tight">Vali-Mail</span>
          </a>
          <nav aria-label="Main" className="hidden items-center gap-6 text-sm font-medium text-[var(--ink-soft)] md:flex">
            {NAV.map(([label, href]) => (
              <a key={href} href={href} className="hover:text-[var(--ink)]">
                {label}
              </a>
            ))}
          </nav>
          <div className="flex items-center gap-2">
            <ThemeToggle />
            <Link to="/login" className="btn-ghost hidden sm:inline-flex">
              Sign in
            </Link>
            <Link to="/register" className="btn-primary">
              Start free
            </Link>
          </div>
        </div>
      </header>

      <main id="top">
        {/* Hero */}
        <section className="mx-auto grid max-w-6xl items-center gap-12 px-4 py-16 sm:px-6 lg:grid-cols-[1.1fr_1fr] lg:py-24">
          <div>
            <p className="page-eyebrow">Email verification</p>
            <h1 className="mt-3 text-4xl font-extrabold leading-tight tracking-tight sm:text-5xl">
              Know which emails will bounce before you hit send.
            </h1>
            <p className="mt-5 max-w-xl text-lg text-[var(--ink-soft)]">
              Vali-Mail checks every address for syntax, domain, mail server and mailbox, flags disposable and
              risky addresses, and sorts your list into valid, risky and invalid.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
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

          <figure className="card overflow-hidden" aria-label="Example results">
            <figcaption className="flex items-center justify-between border-b border-[var(--line)] px-5 py-3 text-xs font-semibold uppercase tracking-[0.14em] text-[var(--ink-mute)]">
              <span>Example results</span>
              <span>{SAMPLE.length} checked</span>
            </figcaption>
            <ul className="divide-y divide-[var(--line)]">
              {SAMPLE.map(([email, status, color, reason]) => (
                <li key={email} className="flex items-center justify-between gap-4 px-5 py-4">
                  <div className="min-w-0">
                    <p className="truncate font-medium">{email}</p>
                    <p className="text-sm text-[var(--ink-mute)]">{reason}</p>
                  </div>
                  <span className="badge shrink-0 font-semibold" style={{ color }}>
                    {status}
                  </span>
                </li>
              ))}
            </ul>
          </figure>
        </section>

        {/* Features */}
        <section id="features" className="border-y border-[var(--line)] bg-[var(--bg-soft)] py-16 sm:py-20">
          <div className="mx-auto max-w-6xl px-4 sm:px-6">
            <p className="page-eyebrow">Features</p>
            <h2 className="mt-2 text-3xl font-bold tracking-tight">Every check a clean list needs</h2>
            <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
              {FEATURES.map((f) => (
                <article key={f.title} className="card p-6">
                  <h3 className="text-lg font-semibold">{f.title}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-[var(--ink-soft)]">{f.text}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        {/* How it works */}
        <section id="how-it-works" className="mx-auto max-w-6xl px-4 py-16 sm:px-6 sm:py-20">
          <p className="page-eyebrow">How it works</p>
          <h2 className="mt-2 text-3xl font-bold tracking-tight">Clean a list in three steps</h2>
          <ol className="mt-10 grid gap-5 md:grid-cols-3">
            {STEPS.map(([title, text], i) => (
              <li key={title} className="card p-6">
                <span className="flex h-9 w-9 items-center justify-center rounded-full bg-[var(--accent-soft)] font-bold text-[var(--accent-dark)]">
                  {i + 1}
                </span>
                <h3 className="mt-4 text-lg font-semibold">{title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-[var(--ink-soft)]">{text}</p>
              </li>
            ))}
          </ol>
        </section>

        {/* Pricing */}
        <section id="pricing" className="border-y border-[var(--line)] bg-[var(--bg-soft)] py-16 sm:py-20">
          <div className="mx-auto max-w-6xl space-y-8 px-4 sm:px-6">
            <div>
              <p className="page-eyebrow">Pricing</p>
              <h2 className="mt-2 text-3xl font-bold tracking-tight">Pay for checks, not for guesses</h2>
              <p className="mt-2 max-w-2xl text-[var(--ink-soft)]">
                Subscribe for the lowest price per check, or buy a one-time pack that never expires.
                {catalog?.refund_unknown ? " Unknown results are never charged." : ""}
              </p>
            </div>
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
                Prices could not be loaded right now. <Link to="/register" className="underline">Create a free account</Link>{" "}
                to see every plan.
              </p>
            ) : (
              <LoadingSpinner label="Loading prices…" />
            )}
          </div>
        </section>

        {/* API */}
        <section id="api" className="mx-auto grid max-w-6xl items-center gap-10 px-4 py-16 sm:px-6 sm:py-20 lg:grid-cols-2">
          <div>
            <p className="page-eyebrow">Developer API</p>
            <h2 className="mt-2 text-3xl font-bold tracking-tight">Verify at sign-up, in your CRM, anywhere</h2>
            <p className="mt-4 text-[var(--ink-soft)]">
              A simple REST API with API keys. Check one address in real time, up to 200 in one request, or upload
              whole files and get a webhook when they're done.
            </p>
            <ul className="mt-6 space-y-2 text-sm text-[var(--ink-soft)]">
              <li>• Same checks and credits as the web app</li>
              <li>• Clear status, sub-status, score and reason for every address</li>
              <li>• Download results by status, in Excel or CSV</li>
            </ul>
            <a href={`${getApiBase()}/docs`} className="btn-secondary mt-8 inline-flex" target="_blank" rel="noreferrer">
              Read the API reference
            </a>
          </div>
          <pre className="overflow-x-auto rounded-[var(--radius-lg)] bg-[var(--code-bg)] p-5 text-sm leading-relaxed text-[var(--code-fg)]">
            {API_SAMPLE}
          </pre>
        </section>

        {/* Trust */}
        <section className="border-y border-[var(--line)] bg-[var(--bg-soft)] py-16 sm:py-20">
          <div className="mx-auto max-w-6xl px-4 sm:px-6">
            <p className="page-eyebrow">Privacy and security</p>
            <h2 className="mt-2 text-3xl font-bold tracking-tight">Your lists stay yours</h2>
            <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
              {[
                ["Private by default", "Each account sees only its own lists and results."],
                ["Encrypted connections", "All traffic uses modern TLS, including post-quantum key exchange."],
                ["Automatic deletion", "Uploaded files and results are deleted automatically after a while."],
                ["No emails sent", "Checks never deliver a message to the people on your list."],
              ].map(([title, text]) => (
                <div key={title} className="card p-6">
                  <h3 className="font-semibold">{title}</h3>
                  <p className="mt-2 text-sm text-[var(--ink-soft)]">{text}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* FAQ */}
        <section id="faq" className="mx-auto max-w-3xl px-4 py-16 sm:px-6 sm:py-20">
          <p className="page-eyebrow">FAQ</p>
          <h2 className="mt-2 text-3xl font-bold tracking-tight">Questions people ask</h2>
          <div className="mt-8 space-y-3">
            {faqs(catalog?.refund_unknown ?? true).map(([q, a]) => (
              <details key={q} className="card group p-5">
                <summary className="cursor-pointer list-none font-semibold marker:hidden">
                  <span className="flex items-center justify-between gap-4">
                    {q}
                    <span aria-hidden className="text-[var(--ink-mute)] transition group-open:rotate-45">
                      +
                    </span>
                  </span>
                </summary>
                <p className="mt-3 text-sm leading-relaxed text-[var(--ink-soft)]">{a}</p>
              </details>
            ))}
          </div>
        </section>

        {/* Call to action */}
        <section className="mx-auto max-w-6xl px-4 pb-20 sm:px-6">
          <div className="card flex flex-col items-start justify-between gap-6 !border-[var(--accent)] bg-[var(--accent-soft)] p-8 sm:flex-row sm:items-center sm:p-10">
            <div>
              <h2 className="text-2xl font-bold tracking-tight">Stop guessing which emails work</h2>
              <p className="mt-2 text-[var(--ink-soft)]">Create a free account and check your first list in minutes.</p>
            </div>
            <Link to="/register" className="btn-primary shrink-0">
              Start free
            </Link>
          </div>
        </section>
      </main>

      <footer className="border-t border-[var(--line)]">
        <div className="mx-auto flex max-w-6xl flex-col gap-4 px-4 py-8 text-sm text-[var(--ink-mute)] sm:flex-row sm:items-center sm:justify-between sm:px-6">
          <div className="flex items-center gap-2">
            <Logo className="h-6 w-6" />
            <span>© {new Date().getFullYear()} Vali-Mail</span>
          </div>
          <nav aria-label="Footer" className="flex flex-wrap gap-5">
            <a href="#pricing" className="hover:text-[var(--ink)]">
              Pricing
            </a>
            <a href={`${getApiBase()}/docs`} className="hover:text-[var(--ink)]">
              API reference
            </a>
            {contactEmail ? (
              <a href={`mailto:${contactEmail}`} className="hover:text-[var(--ink)]">
                Contact
              </a>
            ) : null}
            <Link to="/login" className="hover:text-[var(--ink)]">
              Sign in
            </Link>
          </nav>
        </div>
      </footer>
    </div>
  );
}
