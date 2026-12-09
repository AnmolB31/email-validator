import { useEffect, useRef, useState } from "react";
import { fetchAuthConfig, isMfaChallenge, type AuthUser, type MfaChallenge } from "../api/auth";
import { useAuth } from "../auth/AuthContext";

// Minimal typings for Google Identity Services (https://accounts.google.com/gsi/client)
type GsiCredentialResponse = { credential?: string };
type GsiButtonOptions = {
  type?: "standard" | "icon";
  theme?: "outline" | "filled_blue" | "filled_black";
  size?: "large" | "medium" | "small";
  text?: "signin_with" | "signup_with" | "continue_with" | "signin";
  shape?: "rectangular" | "pill" | "circle" | "square";
  logo_alignment?: "left" | "center";
  width?: number;
};
type GsiId = {
  initialize: (opts: {
    client_id: string;
    callback: (res: GsiCredentialResponse) => void;
    ux_mode?: "popup" | "redirect";
    auto_select?: boolean;
    cancel_on_tap_outside?: boolean;
    context?: "signin" | "signup" | "use";
  }) => void;
  renderButton: (el: HTMLElement, opts: GsiButtonOptions) => void;
};
declare global {
  interface Window {
    google?: { accounts: { id: GsiId } };
  }
}

const GSI_SRC = "https://accounts.google.com/gsi/client";
let gsiPromise: Promise<void> | null = null;

function loadGsi(): Promise<void> {
  if (window.google?.accounts?.id) return Promise.resolve();
  if (!gsiPromise) {
    gsiPromise = new Promise<void>((resolve, reject) => {
      const script = document.createElement("script");
      script.src = GSI_SRC;
      script.async = true;
      script.defer = true;
      script.onload = () => resolve();
      script.onerror = () => {
        gsiPromise = null;
        script.remove();
        reject(new Error("Could not load Google sign-in. Check your connection or ad blocker."));
      };
      document.head.appendChild(script);
    });
  }
  return gsiPromise;
}

type Props = {
  /** Button wording: sign-in page vs. sign-up page */
  mode: "signin" | "signup";
  onSuccess: (user: AuthUser) => void;
  onError: (message: string) => void;
  /** The account uses two-step sign-in: the page asks for the code next */
  onMfa?: (challenge: MfaChallenge) => void;
};

/**
 * "Continue with Google". Renders nothing when the server has no
 * GOOGLE_CLIENT_ID configured, so the page still works without it.
 */
export function GoogleSignInButton({ mode, onSuccess, onError, onMfa }: Props) {
  const { loginWithGoogle } = useAuth();
  const ref = useRef<HTMLDivElement>(null);
  const [clientId, setClientId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // Keep the latest callbacks without re-initialising Google on every render
  const handlers = useRef({ onSuccess, onError, onMfa, loginWithGoogle });
  handlers.current = { onSuccess, onError, onMfa, loginWithGoogle };

  useEffect(() => {
    let cancelled = false;
    fetchAuthConfig()
      .then((cfg) => {
        if (!cancelled) setClientId(cfg.google_client_id || null);
      })
      .catch(() => {
        /* server unreachable: the password form shows its own error */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!clientId) return;
    let cancelled = false;
    loadGsi()
      .then(() => {
        const el = ref.current;
        const gsi = window.google?.accounts?.id;
        if (cancelled || !el || !gsi) return;
        gsi.initialize({
          client_id: clientId,
          ux_mode: "popup",
          context: mode === "signup" ? "signup" : "signin",
          callback: async (res) => {
            if (!res.credential) {
              handlers.current.onError("Google sign-in was cancelled.");
              return;
            }
            setBusy(true);
            try {
              const result = await handlers.current.loginWithGoogle(res.credential);
              if (!isMfaChallenge(result)) handlers.current.onSuccess(result);
              else if (handlers.current.onMfa) handlers.current.onMfa(result);
              else handlers.current.onError("This account uses two-step sign-in. Please continue from the Sign in page.");
            } catch (err) {
              handlers.current.onError(err instanceof Error ? err.message : "Google sign-in failed");
            } finally {
              setBusy(false);
            }
          },
        });
        const dark = document.documentElement.dataset.theme === "dark";
        el.innerHTML = "";
        gsi.renderButton(el, {
          type: "standard",
          theme: dark ? "filled_black" : "outline",
          size: "large",
          text: mode === "signup" ? "signup_with" : "continue_with",
          shape: "rectangular",
          logo_alignment: "center",
          // Google caps the width at 400 px
          width: Math.min(400, Math.max(200, Math.floor(el.parentElement?.clientWidth || 320))),
        });
      })
      .catch((err: Error) => {
        if (!cancelled) handlers.current.onError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, [clientId, mode]);

  if (!clientId) return null;

  return (
    <div className="mb-5 space-y-4">
      <div className="relative flex min-h-[44px] justify-center" aria-busy={busy}>
        <div ref={ref} className={busy ? "pointer-events-none opacity-50" : undefined} />
      </div>
      <div className="flex items-center gap-3 text-xs uppercase tracking-wide text-[var(--ink-mute)]">
        <span className="h-px flex-1 bg-[var(--line)]" />
        or
        <span className="h-px flex-1 bg-[var(--line)]" />
      </div>
    </div>
  );
}
