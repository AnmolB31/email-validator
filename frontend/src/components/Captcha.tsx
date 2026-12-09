import { useEffect, useRef, useState } from "react";
import { fetchAuthConfig } from "../api/auth";

// Cloudflare Turnstile (https://developers.cloudflare.com/turnstile/)
type TurnstileOptions = {
  sitekey: string;
  action?: string;
  theme?: "light" | "dark" | "auto";
  size?: "normal" | "flexible" | "compact";
  callback: (token: string) => void;
  "expired-callback"?: () => void;
  "error-callback"?: () => void;
};
declare global {
  interface Window {
    turnstile?: {
      render: (el: HTMLElement, opts: TurnstileOptions) => string;
      reset: (widgetId: string) => void;
      remove: (widgetId: string) => void;
    };
  }
}

const SCRIPT_SRC = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
let scriptPromise: Promise<void> | null = null;

function loadTurnstile(): Promise<void> {
  if (window.turnstile) return Promise.resolve();
  if (!scriptPromise) {
    scriptPromise = new Promise<void>((resolve, reject) => {
      const script = document.createElement("script");
      script.src = SCRIPT_SRC;
      script.async = true;
      script.onload = () => resolve();
      script.onerror = () => {
        scriptPromise = null;
        script.remove();
        reject(new Error("Could not load the security check. Check your connection or ad blocker, then reload."));
      };
      document.head.appendChild(script);
    });
  }
  return scriptPromise;
}

/** The CAPTCHA site key from the server: null when the CAPTCHA is off, undefined while loading. */
export function useCaptchaSiteKey(): string | null | undefined {
  const [siteKey, setSiteKey] = useState<string | null | undefined>(undefined);
  useEffect(() => {
    let cancelled = false;
    fetchAuthConfig()
      .then((cfg) => !cancelled && setSiteKey(cfg.turnstile_site_key || null))
      // Server unreachable: let the form submit and show its own error
      .catch(() => !cancelled && setSiteKey(null));
    return () => {
      cancelled = true;
    };
  }, []);
  return siteKey;
}

type Props = {
  siteKey: string | null | undefined;
  /** What the check protects, shown in Cloudflare's analytics */
  action: "signup" | "forgot-password" | "login";
  onToken: (token: string | null) => void;
  /** Change this number to get a fresh check (a token works only once) */
  resetSignal?: number;
};

/** "Verify you are human" box. Renders nothing when the CAPTCHA is off. */
export function Captcha({ siteKey, action, onToken, resetSignal = 0 }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const widgetId = useRef<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const tokenHandler = useRef(onToken);
  tokenHandler.current = onToken;

  useEffect(() => {
    if (!siteKey) return;
    let cancelled = false;
    loadTurnstile()
      .then(() => {
        if (cancelled || !ref.current || !window.turnstile) return;
        widgetId.current = window.turnstile.render(ref.current, {
          sitekey: siteKey,
          action,
          theme: document.documentElement.dataset.theme === "dark" ? "dark" : "light",
          size: "flexible",
          callback: (token) => tokenHandler.current(token),
          "expired-callback": () => tokenHandler.current(null),
          "error-callback": () => tokenHandler.current(null),
        });
      })
      .catch((err: Error) => !cancelled && setError(err.message));
    return () => {
      cancelled = true;
      if (widgetId.current && window.turnstile) window.turnstile.remove(widgetId.current);
      widgetId.current = null;
    };
  }, [siteKey, action]);

  useEffect(() => {
    if (resetSignal && widgetId.current && window.turnstile) {
      tokenHandler.current(null);
      window.turnstile.reset(widgetId.current);
    }
  }, [resetSignal]);

  if (!siteKey) return null;
  return (
    <div>
      <div ref={ref} className="min-h-[65px]" />
      {error ? <p className="alert alert-error mt-2">{error}</p> : null}
    </div>
  );
}
