import { Suspense, useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { Logo } from "../components/Logo";
import { SignInNotice } from "../components/SignInNotice";
import { VerifyEmailGate } from "../components/VerifyEmailGate";
import { ThemeToggle } from "../components/ThemeToggle";
import { UserMenu } from "../components/UserMenu";
import { useAuth } from "../auth/AuthContext";
import { useCredits } from "../credits/CreditsContext";

const NAV = [
  { to: "/", label: "Overview", end: true, service: null as string | null },
  { to: "/verify", label: "Verify", end: false, service: "verify" },
  { to: "/bulk", label: "Bulk", end: false, service: "bulk" },
  { to: "/history", label: "History", end: false, service: null },
  { to: "/services", label: "Services", end: false, service: null },
  { to: "/pricing", label: "Pricing", end: false, service: null },
  { to: "/api-docs", label: "API", end: false, service: null },
];

const ACCOUNT_LINKS = [
  { to: "/account", label: "Account settings" },
  { to: "/settings", label: "API keys & lists" },
  { to: "/credits", label: "Credits & billing" },
  { to: "/history", label: "History" },
];

function navClass(isActive: boolean) {
  return [
    "whitespace-nowrap rounded px-3 py-2 text-sm font-medium transition-colors",
    isActive
      ? "bg-accent-soft text-accent-dark"
      : "text-ink-mute hover:bg-surface-soft hover:text-ink",
  ].join(" ");
}

export function AppLayout() {
  const { user, logout } = useAuth();
  // New email/password accounts must confirm their address before using services
  const location = useLocation();
  // Account settings stay reachable so a mistyped sign-up address can be corrected
  const needsVerification =
    user?.role === "user" && user.email_verified === false && !location.pathname.startsWith("/account");
  const { balance, outOfCredits, hasService } = useCredits();
  const navigate = useNavigate();
  const [menuOpen, setMenuOpen] = useState(false);
  const navItems = NAV.filter((item) => !item.service || hasService(item.service));

  // Close the mobile menu on navigation
  useEffect(() => setMenuOpen(false), [location.pathname]);

  function onLogout() {
    logout();
    navigate("/login", { replace: true });
  }

  const creditsChip = (
    <NavLink
      to="/credits"
      className={[
        "badge whitespace-nowrap normal-case tracking-normal",
        outOfCredits ? "bg-bad-soft text-bad" : "bg-ok-soft text-ok",
      ].join(" ")}
      title="Credits & billing"
    >
      {balance == null ? "—" : balance.toLocaleString()} credits
    </NavLink>
  );

  return (
    <div className="flex min-h-screen flex-col bg-[var(--bg)] text-ink">
      <header className="sticky top-0 z-40 border-b border-line backdrop-blur" style={{ background: "var(--header-bg)" }}>
        <div className="shell flex h-16 items-center gap-4">
          <NavLink to="/" className="flex shrink-0 items-center gap-2">
            <Logo className="h-7 w-7" />
            <span className="text-base font-bold tracking-tight">Vali-Mail</span>
          </NavLink>

          <nav className="hidden min-w-0 flex-1 items-center gap-1 lg:flex" aria-label="Main">
            {navItems.map((item) => (
              <NavLink key={item.to} to={item.to} end={item.end} className={({ isActive }) => navClass(isActive)}>
                {item.label}
              </NavLink>
            ))}
          </nav>

          <div className="ml-auto flex shrink-0 items-center gap-2">
            <span className="hidden sm:inline-flex">{creditsChip}</span>
            <ThemeToggle />
            <div className="hidden lg:block">
              <UserMenu
                name={user?.full_name}
                email={user?.email}
                role={user?.role}
                items={ACCOUNT_LINKS}
                onLogout={onLogout}
              />
            </div>
            <button
              type="button"
              className="btn-secondary !px-2.5 lg:hidden"
              aria-label={menuOpen ? "Close menu" : "Open menu"}
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen((v) => !v)}
            >
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden>
                {menuOpen ? (
                  <path d="M6 6l12 12M18 6L6 18" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
                ) : (
                  <path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
                )}
              </svg>
            </button>
          </div>
        </div>

        {menuOpen ? (
          <div className="border-t border-line lg:hidden">
            <nav className="shell grid gap-1 py-3" aria-label="Mobile">
              {navItems.map((item) => (
                <NavLink key={item.to} to={item.to} end={item.end} className={({ isActive }) => navClass(isActive)}>
                  {item.label}
                </NavLink>
              ))}
              <div className="my-2 border-t border-line" />
              {ACCOUNT_LINKS.filter((l) => l.to !== "/history").map((item) => (
                <NavLink key={item.to} to={item.to} className={({ isActive }) => navClass(isActive)}>
                  {item.label}
                </NavLink>
              ))}
              <div className="mt-2 flex items-center justify-between gap-3 px-3">
                <div className="min-w-0">
                  <p className="truncate text-sm font-semibold text-ink">{user?.full_name}</p>
                  <p className="truncate text-xs text-ink-mute">{user?.email}</p>
                </div>
                {creditsChip}
              </div>
              <button type="button" className="btn-danger-outline mt-3" onClick={onLogout}>
                Log out
              </button>
            </nav>
          </div>
        ) : null}
      </header>

      <main className="shell page w-full flex-1">
        <SignInNotice />
        {needsVerification ? (
          <VerifyEmailGate />
        ) : (
          <Suspense fallback={<LoadingSpinner page />}>
            <Outlet />
          </Suspense>
        )}
      </main>

      <footer className="border-t border-line bg-[var(--bg-soft)]">
        <div className="shell flex flex-wrap items-center justify-between gap-3 py-5 text-xs text-ink-mute">
          <p>© {new Date().getFullYear()} Vali-Mail</p>
          <nav className="flex flex-wrap gap-4">
            <NavLink to="/pricing" className="hover:text-ink">Pricing</NavLink>
            <NavLink to="/api-docs" className="hover:text-ink">API</NavLink>
            <NavLink to="/settings" className="hover:text-ink">Settings</NavLink>
          </nav>
        </div>
      </footer>
    </div>
  );
}
