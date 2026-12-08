import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { ChecksMarquee, LiveCheckDemo } from "./AuthShowcase";
import { Logo } from "./Logo";
import { ThemeToggle } from "./ThemeToggle";

/** Shared layout for sign-in and sign-up. */
export function AuthShell({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  return (
    <div className="grid min-h-screen bg-[var(--bg)] lg:grid-cols-2">
      <aside className="relative hidden flex-col justify-between gap-10 overflow-hidden border-r border-line bg-[var(--bg-soft)] p-12 lg:flex">
        <Link to="/" className="flex items-center gap-2" aria-label="Vali-Mail home">
          <Logo className="h-8 w-8" />
          <span className="text-lg font-bold tracking-tight text-ink">Vali-Mail</span>
        </Link>
        <div className="max-w-md">
          <p className="page-eyebrow">Email verification</p>
          <h2 className="mt-3 text-4xl font-bold leading-tight tracking-tight text-ink">
            We ask the mail server, so you don&apos;t have to guess.
          </h2>
          <p className="mt-4 text-ink-soft">
            Vali-Mail checks each address the way a real sender would: it finds the domain&apos;s mail server, asks
            whether the mailbox exists, and hangs up before anything is delivered.
          </p>
          <div className="mt-8">
            <LiveCheckDemo />
          </div>
        </div>
        <div className="space-y-5">
          <ChecksMarquee />
          <p className="text-xs text-ink-mute">© {new Date().getFullYear()} Vali-Mail</p>
        </div>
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
