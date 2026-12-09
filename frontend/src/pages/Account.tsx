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
import { disableMfa, enableMfa, newRecoveryCodes, startMfaSetup, type MfaSetup } from "../api/auth";
import { useAuth } from "../auth/AuthContext";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { PageHeader } from "../components/PageHeader";
import { PasswordRules, passwordMeetsRules } from "../components/PasswordRules";
import { PasswordInput } from "../components/PasswordInput";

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
        description="Update your name, username, email address and password, turn on two-step sign-in, and review recent security activity."
      />
      <ProfileSection profile={profile} onSaved={apply} />
      <EmailSection profile={profile} onChanged={apply} />
      <PasswordSection profile={profile} onChanged={() => getAccountProfile().then(apply)} />
      <TwoStepSection profile={profile} onChanged={() => getAccountProfile().then(apply)} />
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
              <PasswordInput
                className="input"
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
            <PasswordInput
              className="input"
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
              required
              autoComplete="current-password"
            />
          </label>
        ) : null}
        <label className="block space-y-1.5">
          <span className="field-label">New password</span>
          <PasswordInput
            className="input"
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
          <PasswordInput
            className="input"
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

function RecoveryCodes({ codes, onDone }: { codes: string[]; onDone: () => void }) {
  function download() {
    const text = `Vali-Mail recovery codes\nEach code works once, if you can't use your authenticator app.\n\n${codes.join("\n")}\n`;
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "vali-mail-recovery-codes.txt";
    a.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
  }
  return (
    <div className="space-y-3">
      <p className="alert alert-info">
        Save these recovery codes somewhere safe (a password manager is ideal). Each one signs you in once if you lose
        your phone. They won&apos;t be shown again.
      </p>
      <ul className="grid grid-cols-2 gap-2 font-mono text-sm sm:grid-cols-5">
        {codes.map((c) => (
          <li key={c} className="rounded-lg border border-line bg-surface-soft px-2 py-1.5 text-center">
            {c}
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-secondary" onClick={download}>
          Download codes
        </button>
        <button type="button" className="btn-primary" onClick={onDone}>
          I&apos;ve saved them
        </button>
      </div>
    </div>
  );
}

/** Two-step sign-in with an authenticator app (TOTP), plus one-time recovery codes. */
function TwoStepSection({ profile, onChanged }: { profile: AccountProfile; onChanged: () => Promise<void> }) {
  const enabled = profile.user.mfa_enabled === true;
  const isAdmin = profile.user.role === "admin";
  const [setup, setSetup] = useState<MfaSetup | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [code, setCode] = useState("");
  const [action, setAction] = useState<"off" | "codes" | null>(null);
  const [status, setStatus] = useState<Status>(null);
  const [busy, setBusy] = useState(false);

  async function run(work: () => Promise<void>, fallback: string) {
    setBusy(true);
    setStatus(null);
    try {
      await work();
    } catch (err) {
      setStatus({ kind: "error", text: message(err, fallback) });
    } finally {
      setBusy(false);
    }
  }

  const codeInput = (
    <label className="block space-y-1.5">
      <span className="field-label">{action === null ? "6-digit code from the app" : "Code from your app (or a recovery code)"}</span>
      <input
        className="input max-w-xs font-mono tracking-[0.2em]"
        inputMode="numeric"
        autoComplete="one-time-code"
        value={code}
        onChange={(e) => setCode(e.target.value)}
        maxLength={32}
        placeholder="123456"
        required
      />
    </label>
  );

  return (
    <Section
      title="Two-step sign-in"
      description={
        enabled
          ? "On. Signing in needs your password and a code from your authenticator app."
          : `Protect your account with a code from an authenticator app (Google Authenticator, Microsoft Authenticator, 1Password…) as well as your password.${isAdmin ? " Strongly recommended for admin accounts." : ""}`
      }
    >
      {codes ? (
        <RecoveryCodes
          codes={codes}
          onDone={() => {
            setCodes(null);
            setStatus({ kind: "success", text: "Two-step sign-in is set up." });
          }}
        />
      ) : setup ? (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            void run(async () => {
              const next = await enableMfa(code.trim());
              setSetup(null);
              setCode("");
              setCodes(next);
              await onChanged();
            }, "Could not turn on two-step sign-in");
          }}
        >
          <ol className="list-decimal space-y-1 pl-5 text-sm text-ink-mute">
            <li>Open your authenticator app and add an account.</li>
            <li>Scan this QR code, or type the setup key.</li>
            <li>Enter the 6-digit code the app shows.</li>
          </ol>
          <div className="flex flex-col gap-4 sm:flex-row sm:items-center">
            <img src={setup.qr_svg} alt="QR code for your authenticator app" className="h-44 w-44 rounded-lg border border-line bg-white p-1" />
            <div className="min-w-0 space-y-1">
              <p className="field-label">Setup key</p>
              <p className="break-all font-mono text-sm text-ink">{setup.secret.replace(/(.{4})/g, "$1 ").trim()}</p>
            </div>
          </div>
          {codeInput}
          <div className="flex flex-wrap gap-2">
            <button type="submit" className="btn-primary" disabled={busy || code.trim().length < 6}>
              {busy ? "Checking…" : "Confirm and turn on"}
            </button>
            <button type="button" className="btn-secondary" onClick={() => setSetup(null)} disabled={busy}>
              Cancel
            </button>
          </div>
        </form>
      ) : enabled ? (
        <div className="space-y-4">
          <p className="text-sm text-ink-mute">
            Recovery codes left: <span className="font-semibold text-ink">{profile.user.mfa_recovery_codes_left ?? 0}</span>
          </p>
          {action ? (
            <form
              className="space-y-4"
              onSubmit={(e) => {
                e.preventDefault();
                void run(async () => {
                  if (action === "off") {
                    await disableMfa(code.trim());
                    setStatus({ kind: "success", text: "Two-step sign-in is off." });
                  } else {
                    setCodes(await newRecoveryCodes(code.trim()));
                  }
                  setAction(null);
                  setCode("");
                  await onChanged();
                }, "That code didn't work");
              }}
            >
              {codeInput}
              <div className="flex flex-wrap gap-2">
                <button type="submit" className={action === "off" ? "btn-danger" : "btn-primary"} disabled={busy || code.trim().length < 6}>
                  {action === "off" ? "Turn off two-step sign-in" : "Get new recovery codes"}
                </button>
                <button type="button" className="btn-secondary" onClick={() => setAction(null)} disabled={busy}>
                  Cancel
                </button>
              </div>
            </form>
          ) : (
            <div className="flex flex-wrap gap-2">
              <button type="button" className="btn-secondary" onClick={() => setAction("codes")}>
                New recovery codes
              </button>
              <button type="button" className="btn-secondary" onClick={() => setAction("off")}>
                Turn off
              </button>
            </div>
          )}
        </div>
      ) : (
        <button
          type="button"
          className="btn-primary"
          disabled={busy}
          onClick={() => void run(async () => setSetup(await startMfaSetup()), "Could not start the setup")}
        >
          {busy ? "Starting…" : "Turn on two-step sign-in"}
        </button>
      )}
      <StatusLine status={status} />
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
