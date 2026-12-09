import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Logo } from "./Logo";
import { ThemeToggle } from "./ThemeToggle";

type NavItem = readonly [label: string, href: `#${string}`];

/** Section whose middle band is on screen right now (for the nav highlight). */
function useActiveSection(ids: string[]) {
  const [active, setActive] = useState<string | null>(null);
  useEffect(() => {
    if (typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) if (entry.isIntersecting) setActive(entry.target.id);
      },
      { rootMargin: "-45% 0px -50% 0px" }
    );
    const els = ids.map((id) => document.getElementById(id)).filter((el): el is HTMLElement => !!el);
    els.forEach((el) => observer.observe(el));
    // Above the first section (the hero) nothing is highlighted
    const onTop = () => window.scrollY < 200 && setActive(null);
    window.addEventListener("scroll", onTop, { passive: true });
    return () => {
      observer.disconnect();
      window.removeEventListener("scroll", onTop);
    };
  }, [ids.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps
  return active;
}

/** Sticky landing-page header: open at the top, a floating frosted bar once you scroll. */
export function LandingHeader({ nav }: { nav: readonly NavItem[] }) {
  const [scrolled, setScrolled] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [hovered, setHovered] = useState<string | null>(null);
  const progressRef = useRef<HTMLSpanElement>(null);
  const linkRefs = useRef<Record<string, HTMLAnchorElement | null>>({});
  const [pill, setPill] = useState<{ left: number; width: number } | null>(null);
  const active = useActiveSection(nav.map(([, href]) => href.slice(1)));

  // Scroll state and reading progress (progress is written straight to the DOM: no re-render per frame)
  useEffect(() => {
    let frame = 0;
    const update = () => {
      frame = 0;
      const y = window.scrollY;
      setScrolled(y > 16);
      const max = document.documentElement.scrollHeight - window.innerHeight;
      if (progressRef.current) progressRef.current.style.transform = `scaleX(${max > 0 ? Math.min(1, y / max) : 0})`;
    };
    const onScroll = () => {
      if (!frame) frame = requestAnimationFrame(update);
    };
    update();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
    };
  }, []);

  // The pill sits behind the hovered item, else the section being read
  const target = hovered ?? (active ? `#${active}` : null);
  useLayoutEffect(() => {
    const el = target ? linkRefs.current[target] : null;
    setPill(el ? { left: el.offsetLeft, width: el.offsetWidth } : null);
  }, [target, scrolled]);

  // Close the phone menu with Escape
  useEffect(() => {
    if (!menuOpen) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setMenuOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [menuOpen]);

  return (
    <header className="sticky top-0 z-40 px-3 pt-3 sm:px-5">
      <div
        className={`relative mx-auto flex items-center justify-between gap-4 overflow-hidden border transition-all duration-500 ease-[cubic-bezier(0.2,0.7,0.2,1)] ${
          scrolled || menuOpen
            ? "max-w-5xl rounded-2xl border-[var(--line)] bg-[var(--header-bg)] px-4 py-2 shadow-lift backdrop-blur-xl sm:px-5"
            : "max-w-6xl rounded-none border-transparent bg-transparent px-1 py-3 sm:px-1"
        }`}
      >
        <a href="#top" className="group flex items-center gap-2" onClick={() => setMenuOpen(false)}>
          <Logo className="h-8 w-8 transition-transform duration-300 group-hover:-rotate-6" />
          <span className="text-lg font-bold tracking-tight">Vali-Mail</span>
        </a>

        <nav
          aria-label="Main"
          className="relative hidden items-center md:flex"
          onMouseLeave={() => setHovered(null)}
        >
          <span
            aria-hidden
            className="absolute inset-y-0 rounded-full bg-[var(--bg-soft)] ring-1 ring-[var(--line)] transition-all duration-300 ease-[cubic-bezier(0.2,0.7,0.2,1)]"
            style={{
              left: pill?.left ?? 0,
              width: pill?.width ?? 0,
              opacity: pill ? 1 : 0,
            }}
          />
          {nav.map(([label, href]) => {
            const isActive = active === href.slice(1);
            return (
              <a
                key={href}
                ref={(el) => {
                  linkRefs.current[href] = el;
                }}
                href={href}
                aria-current={isActive ? "true" : undefined}
                onMouseEnter={() => setHovered(href)}
                onFocus={() => setHovered(href)}
                onBlur={() => setHovered(null)}
                className={`relative z-10 rounded-full px-3.5 py-1.5 text-sm font-medium transition-colors duration-200 ${
                  isActive || hovered === href ? "text-[var(--ink)]" : "text-[var(--ink-soft)]"
                }`}
              >
                {label}
              </a>
            );
          })}
        </nav>

        <div className="flex items-center gap-2">
          <ThemeToggle />
          <Link to="/login" className="btn-ghost hidden sm:inline-flex">
            Sign in
          </Link>
          <Link to="/register" className="btn-primary group hidden sm:inline-flex">
            Start free
            <span aria-hidden className="ml-1.5 inline-block transition-transform duration-200 group-hover:translate-x-1">
              →
            </span>
          </Link>
          <button
            type="button"
            className="relative flex h-10 w-10 items-center justify-center rounded-full border border-[var(--line)] md:hidden"
            aria-label={menuOpen ? "Close menu" : "Open menu"}
            aria-expanded={menuOpen}
            aria-controls="landing-menu"
            onClick={() => setMenuOpen((open) => !open)}
          >
            <span
              className={`absolute h-[1.5px] w-4 bg-current transition-transform duration-300 ${
                menuOpen ? "rotate-45" : "-translate-y-[4px]"
              }`}
            />
            <span
              className={`absolute h-[1.5px] w-4 bg-current transition-transform duration-300 ${
                menuOpen ? "-rotate-45" : "translate-y-[4px]"
              }`}
            />
          </button>
        </div>

        {/* Reading progress */}
        <span
          ref={progressRef}
          aria-hidden
          className={`absolute inset-x-0 bottom-0 h-[2px] origin-left bg-[var(--accent)] transition-opacity duration-300 ${
            scrolled ? "opacity-100" : "opacity-0"
          }`}
          style={{ transform: "scaleX(0)" }}
        />
      </div>

      {/* Phone menu */}
      <div
        id="landing-menu"
        className={`absolute inset-x-3 top-full mx-auto mt-2 max-w-5xl origin-top overflow-hidden sm:inset-x-5 rounded-2xl border border-[var(--line)] bg-[var(--bg-elevated)] shadow-lift transition-all duration-300 md:hidden ${
          menuOpen ? "visible scale-y-100 opacity-100" : "invisible scale-y-95 opacity-0"
        }`}
      >
        <nav aria-label="Mobile" className="flex flex-col p-2">
          {nav.map(([label, href], i) => (
            <a
              key={href}
              href={href}
              onClick={() => setMenuOpen(false)}
              className="flex items-center justify-between rounded-xl px-4 py-3 text-base font-medium hover:bg-[var(--bg-soft)]"
            >
              {label}
              <span className="font-mono text-xs text-[var(--ink-mute)]">{String(i + 1).padStart(2, "0")}</span>
            </a>
          ))}
        </nav>
        <div className="grid grid-cols-2 gap-2 border-t border-[var(--line)] p-3">
          <Link to="/login" className="btn-secondary justify-center">
            Sign in
          </Link>
          <Link to="/register" className="btn-primary justify-center">
            Start free →
          </Link>
        </div>
      </div>
    </header>
  );
}
