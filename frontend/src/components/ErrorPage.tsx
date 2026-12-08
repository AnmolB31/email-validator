import { ErrorMascot, type MascotMood } from "./ErrorMascot";
import { Logo } from "./Logo";

type Props = {
  /** Short label above the title, e.g. "404" or "Error" */
  code: string;
  title: string;
  description: string;
  /** How the envelope mascot looks: lost (404), broken (crash), asleep (server down), updated */
  mood: MascotMood;
  /** Show a "Try again" button that reloads the page */
  retry?: boolean;
};

/**
 * Full-page message for when something goes wrong: an unknown page, a crash, or a server
 * that cannot be reached. Plain links on purpose: they work even after a crash and give
 * the app a fresh start.
 */
export function ErrorPage({ code, title, description, mood, retry = false }: Props) {
  return (
    <main className="flex min-h-screen flex-col bg-[var(--bg)]">
      <a href="/" className="flex items-center gap-2 p-4 sm:p-6">
        <Logo className="h-7 w-7" />
        <span className="font-bold tracking-tight text-ink">Vali-Mail</span>
      </a>
      <div className="flex flex-1 items-center justify-center px-4 pb-16">
        <div role="alert" className="card w-full max-w-md animate-rise p-8 text-center">
          <ErrorMascot mood={mood} />
          <p className="page-eyebrow mt-4">{code}</p>
          <h1 className="mt-2 text-2xl font-bold tracking-tight text-ink">{title}</h1>
          <p className="mt-2 text-sm text-ink-mute">{description}</p>
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            {retry ? (
              <button type="button" className="btn-primary" onClick={() => window.location.reload()}>
                Try again
              </button>
            ) : null}
            <a href="/" className={retry ? "btn-secondary" : "btn-primary"}>
              Back to home
            </a>
          </div>
        </div>
      </div>
    </main>
  );
}
