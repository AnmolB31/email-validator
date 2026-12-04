import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { CurrencySelect } from "./CurrencySelect";

type Item = { to: string; label: string };

/** Avatar button with an account dropdown (never logs out on a single click). */
export function UserMenu({
  name,
  email,
  role,
  items = [],
  onLogout,
}: {
  name?: string | null;
  email?: string | null;
  role?: string | null;
  items?: Item[];
  onLogout: () => void;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onClick = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onClick);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const initial = (name?.trim().charAt(0) || email?.charAt(0) || "U").toUpperCase();

  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="Account menu"
        className="flex h-9 w-9 items-center justify-center rounded-full bg-[var(--accent)] text-sm font-bold text-white ring-offset-2 ring-offset-[var(--bg)] transition hover:ring-2 hover:ring-[var(--accent-soft)]"
      >
        {initial}
      </button>
      {open ? (
        <div
          role="menu"
          className="card absolute right-0 top-11 z-50 w-64 overflow-hidden p-0 shadow-lift"
        >
          <div className="border-b border-line px-4 py-3">
            <p className="truncate text-sm font-semibold text-ink">{name || "Account"}</p>
            <p className="truncate text-xs text-ink-mute">{email}</p>
            {role ? <p className="mt-1 text-[11px] uppercase tracking-wider text-ink-mute">{role}</p> : null}
          </div>
          <div className="py-1">
            {items.map((item) => (
              <Link
                key={item.to}
                to={item.to}
                role="menuitem"
                onClick={() => setOpen(false)}
                className="block px-4 py-2 text-sm text-ink-soft hover:bg-surface-soft hover:text-ink"
              >
                {item.label}
              </Link>
            ))}
          </div>
          <div className="border-t border-line px-4 py-3">
            <CurrencySelect />
          </div>
          <button
            type="button"
            role="menuitem"
            onClick={onLogout}
            className="block w-full border-t border-line px-4 py-2.5 text-left text-sm font-semibold text-bad hover:bg-bad-soft"
          >
            Log out
          </button>
        </div>
      ) : null}
    </div>
  );
}
