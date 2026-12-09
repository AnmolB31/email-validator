import { FormEvent, ReactNode, useCallback, useEffect, useState } from "react";
import {
  cancelEmailChange,
  changeAccountPassword,
  getAccountProfile,
  requestEmailChange,
  resendEmailChange,
  updateAccountProfile,
  type AccountEvent,
  type AccountProfile,
} from "../api/account";
import { useAuth } from "../auth/AuthContext";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { PageHeader } from "../components/PageHeader";
import { PasswordRules, passwordMeetsRules } from "../components/PasswordRules";

type Status = { kind: "success" | "error" | "info"; text: string } | null;

const EVENT_LABELS: Record<string, string> = {
  signup: "Account created",
  email_verified: "Email address verified",
  email_change_requested: "Email change requested",
  email_changed: "Email address changed",
  password_changed: "Password changed",
  password_set: "Password set",
  password_reset: "Password reset by email link",
  username_changed: "Username changed",
  profile_updated: "Profile updated",
  google_linked: "Google account linked",
};

function fmt(date: string | null | undefined): string {
  return date ? new Date(date).toLocaleString() : "—";
}

function message(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback;
}

function Section({ title, description, children }: { title: string; description?: string; children: ReactNode }) {
  return (
    <section className="card space-y-4 p-6">
      <div>
        <h2 className="font-display text-lg font-semibold text-ink">{title}</h2>
        {description ? <p className="mt-1 text-sm text-ink-mute">{description}</p> : null}
      </div>
      {children}
    </section>
  );
}

function StatusLine({ status }: { status: Status }) {
  if (!status) return null;
  return <p className={`alert alert-${status.kind}`}>{status.text}</p>;
}

/** Profile, email, password and security history for the signed-in user (users and admins). */
export function AccountPage() {
  const { refresh } = useAuth();
  const [profile, setProfile] = useState<AccountProfile | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const apply = useCallback(
    async (next: AccountProfile) => {
      setProfile(next);
      await refresh(); // keep the header / gate in sync
    },
    [refresh]
  );

  useEffect(() => {
    getAccountProfile()
      .then(setProfile)
      .catch((err) => setLoadError(message(err, "Could not load your account")));
  }, []);

  if (loadError) return <p className="alert alert-error">{loadError}</p>;
  if (!profile) return <LoadingSpinner page label="Loading your account…" />;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Account"
        title="Account settings"
        description="Update your name, username, email address and password, and review recent security activity."
      />
      <ProfileSection profile={profile} onSaved={apply} />
      <EmailSection profile={profile} onChanged={apply} />
      <PasswordSection profile={profile} onChanged={() => getAccountProfile().then(apply)} />
      <ActivitySection events={profile.events} lastLogin={profile.last_login_at} />
    </div>
  );
}

function ProfileSection({ profile, onSaved }: { profile: AccountProfile; onSaved: (p: AccountProfile) => Promise<void> }) {
  const [fullName, setFullName] = useState(profile.user.full_name);
  const [username, setUsername] = useState(profile.user.username);
  const [status, setStatus] = useState<Status>(null);
  const [busy, setBusy] = useState(false);
  const dirty = fullName.trim() !== profile.user.full_name || username.trim().toLowerCase() !== profile.user.username;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setStatus(null);
    try {
      const changes: { username?: string; full_name?: string } = {};
      if (fullName.trim() !== profile.user.full_name) changes.full_name = fullName.trim();
      if (username.trim().toLowerCase() !== profile.user.username) changes.username = username.trim();
      const next = await updateAccountProfile(changes);
      setFullName(next.user.full_name);
      setUsername(next.user.username);
      await onSaved(next);
      setStatus({ kind: "success", text: "Profile saved." });
    } catch (err) {
      setStatus({ kind: "error", text: message(err, "Could not save your profile") });
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section title="Profile" description="Your name is shown in the app; your username is unique across Vali-Mail.">
      <form className="grid gap-4 sm:grid-cols-2" onSubmit={onSubmit}>
        <label className="block space-y-1.5">
          <span className="field-label">Full name</span>
          <input
            className="input"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            required
            minLength={2}
            maxLength={120}
            autoComplete="name"
          />
        </label>
        <label className="block space-y-1.5">
          <span className="field-label">Username</span>
          <input
            className="input"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            required
            minLength={3}
            maxLength={30}
            pattern="[A-Za-z][A-Za-z0-9._\-]{2,29}"
            title="3–30 chars; start with a letter; letters, numbers, . _ - only"
            autoComplete="username"
          />
          <span className="block text-[11px] text-[var(--ink-mute)]">
            Starts with a letter; letters, numbers, dots, underscores, hyphens.
          </span>
        </label>
        <div className="sm:col-span-2 space-y-3">
          <StatusLine status={status} />
          <button type="submit" className="btn-primary" disabled={busy || !dirty}>
            {busy ? "Saving…" : "Save profile"}
          </button>
        </div>
      </form>
    </Section>
  );
}

function EmailSection({ profile, onChanged }: { profile: AccountProfile; onChanged: (p: AccountProfile) => Promise<void> }) {
  const { user } = profile;
  const hasPassword = user.has_password !== false;
  const verified = user.email_verified !== false;
  const needsPassword = verified; // unverified sign-ups can fix a typo without it
  const [newEmail, setNewEmail] = useState("");
  const [password, setPassword] = useState("");
  const [status, setStatus] = useState<Status>(null);
  const [busy, setBusy] = useState(false);

  async function run(action: () => Promise<AccountProfile>, success: (p: AccountProfile) => string) {
    setBusy(true);
    setStatus(null);
    try {
      const next = await action();
      await onChanged(next);
      setStatus({ kind: "success", text: success(next) });
      return true;
    } catch (err) {
      setStatus({ kind: "error", text: message(err, "Something went wrong") });
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const ok = await run(
      () => requestEmailChange(newEmail.trim(), needsPassword ? password : null),
      (next) =>
        next.pending_email
          ? `We sent a confirmation link to ${next.pending_email}. Your email changes once you open it.`
          : `Your email is now ${next.user.email}. We sent a verification link there.`
    );
    if (ok) {
      setNewEmail("");
      setPassword("");
    }
  }

  return (
    <Section
      title="Email address"
      description="Used to sign in and for account emails. A new address must be confirmed from a link we send to it."
    >
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-sm font-semibold text-ink">{user.email}</p>
        <span className={`badge ${verified ? "bg-ok-soft text-ok" : "bg-bad-soft text-bad"}`}>
          {verified ? "Verified" : "Not verified"}
        </span>
        {user.google_linked ? <span className="badge bg-surface-soft text-ink-mute">Google sign-in linked</span> : null}
      </div>

      {profile.pending_email ? (
        <div className="alert alert-info space-y-2">
          <p>
            Waiting for confirmation: <strong>{profile.pending_email}</strong>. Open the link we sent there
            (valid until {fmt(profile.pending_email_expires_at)}). Until then you keep using {user.email}.
          </p>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              className="btn-secondary"
              disabled={busy}
              onClick={() => void run(resendEmailChange, (p) => `A new link was sent to ${p.pending_email}.`)}
            >
              Resend link
            </button>
            <button
              type="button"
              className="btn-secondary"
              disabled={busy}
              onClick={() => void run(cancelEmailChange, () => "Email change cancelled.")}
            >
              Cancel change
            </button>
          </div>
        </div>
      ) : null}

      {needsPassword && !hasPassword ? (
        <p className="alert alert-warning">
          Your account signs in with Google only. Set a password below before changing your email address.
        </p>
      ) : (
        <form className="grid gap-4 sm:grid-cols-2" onSubmit={onSubmit}>
          <label className="block space-y-1.5">
            <span className="field-label">New email address</span>
            <input
              className="input"
              type="email"
              value={newEmail}
              onChange={(e) => setNewEmail(e.target.value)}
              required
              autoComplete="email"
            />
          </label>
          {needsPassword ? (
            <label className="block space-y-1.5">
              <span className="field-label">Current password</span>
              <input
                className="input"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                autoComplete="current-password"
              />
            </label>
          ) : null}
          <div className="sm:col-span-2 space-y-3">
            <StatusLine status={status} />
            <button type="submit" className="btn-primary" disabled={busy || !newEmail.trim()}>
              {busy ? "Sending…" : "Change email"}
            </button>
          </div>
        </form>
      )}
      {needsPassword && !hasPassword ? <StatusLine status={status} /> : null}
    </Section>
  );
}

function PasswordSection({ profile, onChanged }: { profile: AccountProfile; onChanged: () => Promise<void> }) {
  const hasPassword = profile.user.has_password !== false;
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [status, setStatus] = useState<Status>(null);
  const [busy, setBusy] = useState(false);
  const mismatch = confirm.length > 0 && confirm !== next;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (next !== confirm) {
      setStatus({ kind: "error", text: "The new passwords do not match." });
      return;
    }
    setBusy(true);
    setStatus(null);
    try {
      const res = await changeAccountPassword(hasPassword ? current : null, next);
      setCurrent("");
      setNext("");
      setConfirm("");
      await onChanged();
      setStatus({ kind: "success", text: res.message });
    } catch (err) {
      setStatus({ kind: "error", text: message(err, "Could not change your password") });
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section
      title={hasPassword ? "Password" : "Set a password"}
      description={
        hasPassword
          ? `Last changed: ${fmt(profile.password_changed_at)}. Changing it signs you out on every other device.`
          : "You sign in with Google. Add a password to also sign in with your email address."
      }
    >
      <form className="grid gap-4 sm:grid-cols-2" onSubmit={onSubmit}>
        {hasPassword ? (
          <label className="block space-y-1.5 sm:col-span-2 sm:max-w-[calc(50%-0.5rem)]">
            <span className="field-label">Current password</span>
            <input
              className="input"
              type="password"
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
              required
              autoComplete="current-password"
            />
          </label>
        ) : null}
        <label className="block space-y-1.5">
          <span className="field-label">New password</span>
          <input
            className="input"
            type="password"
            value={next}
            onChange={(e) => setNext(e.target.value)}
            required
            minLength={8}
            maxLength={128}
            autoComplete="new-password"
          />
        </label>
        <label className="block space-y-1.5">
          <span className="field-label">Confirm new password</span>
          <input
            className="input"
            type="password"
            value={confirm}
            onChange={(e) => setConfirm(e.target.value)}
            required
            autoComplete="new-password"
          />
          {mismatch ? <span className="block text-[11px] text-[var(--bad)]">Passwords do not match</span> : null}
        </label>
        <div className="sm:col-span-2 space-y-3">
          <PasswordRules password={next} />
          <StatusLine status={status} />
          <button
            type="submit"
            className="btn-primary"
            disabled={busy || !passwordMeetsRules(next) || next !== confirm || (hasPassword && !current)}
          >
            {busy ? "Saving…" : hasPassword ? "Change password" : "Set password"}
          </button>
        </div>
      </form>
    </Section>
  );
}

function ActivitySection({ events, lastLogin }: { events: AccountEvent[]; lastLogin: string | null }) {
  return (
    <Section
      title="Security activity"
      description={`Recent changes to your account. Last sign-in: ${fmt(lastLogin)}. If something looks wrong, change your password.`}
    >
      {events.length ? (
        <ul className="divide-y divide-[var(--line)] border-t border-line">
          {events.map((e, i) => (
            <li key={`${e.created_at}-${i}`} className="flex flex-wrap items-baseline justify-between gap-2 py-2.5">
              <div className="min-w-0">
                <p className="text-sm font-medium text-ink">{EVENT_LABELS[e.event_type] ?? e.event_type}</p>
                {e.detail ? <p className="truncate text-xs text-ink-mute">{e.detail}</p> : null}
              </div>
              <p className="text-xs text-ink-mute">
                {fmt(e.created_at)}
                {e.location ? ` · ${e.location}` : ""}
                {e.ip_address ? ` · ${e.ip_address}` : ""}
              </p>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-ink-mute">No activity recorded yet.</p>
      )}
      {events.some((e) => e.location) ? (
        <p className="mt-2 text-right text-[11px] text-ink-mute">
          <a href="https://db-ip.com" target="_blank" rel="noreferrer" className="hover:underline">
            IP Geolocation by DB-IP
          </a>
        </p>
      ) : null}
    </Section>
  );
}
