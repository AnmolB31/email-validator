import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Logo } from "./Logo";
import { ThemeToggle } from "./ThemeToggle";

const POINTS = [
  "Verify single emails, batches of 200, or lists of 50,000",
  "Syntax, domain, MX, mailbox, catch-all and disposable checks",
  "Excel and CSV results split into valid, risky and invalid",
];

/** Shared layout for sign-in and sign-up. */
export function AuthShell({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  return (
    <div className="grid min-h-screen bg-[var(--bg)] lg:grid-cols-2">
      <aside className="relative hidden flex-col justify-between overflow-hidden border-r border-line bg-[var(--bg-soft)] p-12 lg:flex">
        <Link to="/" className="flex items-center gap-2" aria-label="Vali-Mail home">
          <Logo className="h-8 w-8" />
          <span className="text-lg font-bold tracking-tight text-ink">Vali-Mail</span>
        </Link>
        <div className="max-w-md">
          <p className="page-eyebrow">Email verification</p>
          <h2 className="mt-3 text-4xl font-bold leading-tight tracking-tight text-ink">
            Clean lists. Fewer bounces. Better sender reputation.
          </h2>
          <ul className="mt-8 space-y-3">
            {POINTS.map((p) => (
              <li key={p} className="flex gap-3 text-sm text-ink-soft">
                <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-[var(--accent)]" />
                {p}
              </li>
            ))}
          </ul>
        </div>
        <p className="text-xs text-ink-mute">© {new Date().getFullYear()} Vali-Mail</p>
      </aside>

      <main className="flex flex-col">
        <div className="flex items-center justify-between p-4 sm:p-6">
          <Link to="/" className="flex items-center gap-2 lg:invisible" aria-label="Vali-Mail home">
            <Logo className="h-7 w-7" />
            <span className="font-bold tracking-tight text-ink">Vali-Mail</span>
          </Link>
          <ThemeToggle />
        </div>
        <div className="flex flex-1 items-center justify-center px-4 pb-12">
          <div className="w-full max-w-md">
            <h1 className="page-title !mt-0">{title}</h1>
            <p className="page-subtitle">{subtitle}</p>
            <div className="card mt-6 p-6 sm:p-8">{children}</div>
          </div>
        </div>
      </main>
    </div>
  );
}
