// Empty string = same origin (production behind Caddy, which proxies /api).
const RAW_API_BASE = import.meta.env.VITE_API_BASE_URL as string | undefined;
const API_BASE = (RAW_API_BASE === undefined ? "http://localhost:8000" : RAW_API_BASE).replace(
  /\/+$/,
  ""
);
const TOKEN_KEY = "vali_mail_token";
/**
 * Same host as the page (Caddy on Hostinger, or localhost in development): the session
 * lives in the API's HttpOnly cookie, out of reach of page scripts, and localStorage
 * keeps only this marker that a session exists. A frontend on another site
 * (Netlify + Render) can't rely on cross-site cookies, so it keeps the token as before.
 */
const COOKIE_MARKER = "cookie";
const COOKIE_SESSION = (() => {
  if (!API_BASE) return true;
  try {
    return new URL(API_BASE).hostname === window.location.hostname;
  } catch {
    return false;
  }
})();

export function getApiBase(): string {
  return API_BASE;
}

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) localStorage.setItem(TOKEN_KEY, COOKIE_SESSION ? COOKIE_MARKER : token);
  else localStorage.removeItem(TOKEN_KEY);
}

/** Headers every call sends: the bearer token when there is one, and the header the
 * API requires on cookie-signed writes (a cross-site form can't add it: CSRF). */
function authHeaders(headers: Headers): Headers {
  const token = getStoredToken();
  if (token && token !== COOKIE_MARKER) headers.set("Authorization", `Bearer ${token}`);
  headers.set("X-Requested-With", "vali-mail");
  return headers;
}

export class ApiError extends Error {
  status: number;
  /** The rest of the error body, e.g. { captcha_required: true } */
  data: Record<string, unknown>;
  constructor(message: string, status: number, data: Record<string, unknown> = {}) {
    super(message);
    this.status = status;
    this.data = data;
  }
}

export async function apiRequest<T>(path: string, options?: RequestInit): Promise<T> {
  const headers = authHeaders(new Headers(options?.headers || {}));
  if (options?.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { ...options, headers, credentials: "include" });
  } catch {
    throw new ApiError(
      API_BASE
        ? `Cannot reach the API at ${API_BASE}. Check your connection or try again shortly.`
        : "Cannot reach the server. Check your connection or try again shortly.",
      0
    );
  }
  if (!response.ok) {
    let detail: string = "Request failed";
    let body: Record<string, unknown> = {};
    try {
      const data = await response.json();
      if (data && typeof data === "object") body = data;
      detail = data.detail || detail;
      if (Array.isArray(detail)) {
        detail = detail.map((d: { msg?: string }) => d.msg || "Validation error").join(", ");
      }
    } catch {
      detail = response.statusText || detail;
    }
    if (response.status === 401) {
      setStoredToken(null);
      const publicAuthPage = ["/login", "/register", "/forgot-password", "/reset-password", "/verify-email", "/unsubscribe"].some((p) =>
        window.location.pathname.startsWith(p)
      );
      if (!publicAuthPage) {
        window.location.assign("/login");
      }
    }
    if (response.status === 402) {
      const msg =
        typeof detail === "string" && detail
          ? detail
          : "Out of credits. Services are paused until your wallet is topped up.";
      throw new ApiError(msg, 402);
    }
    throw new ApiError(typeof detail === "string" ? detail : "Request failed", response.status, body);
  }

  if (response.status === 204) return undefined as T;
  try {
    return (await response.json()) as T;
  } catch {
    // e.g. an HTML page from a proxy or a wrong API address instead of JSON
    throw new ApiError("The server sent an unexpected response. Please try again.", response.status);
  }
}

export async function apiDownload(path: string, filename: string): Promise<void> {
  const response = await fetch(`${API_BASE}${path}`, { headers: authHeaders(new Headers()), credentials: "include" });
  if (!response.ok) {
    let detail = "Download failed";
    try {
      const data = await response.json();
      if (typeof data.detail === "string") detail = data.detail;
    } catch {
      /* not JSON */
    }
    throw new ApiError(detail, response.status);
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.style.display = "none";
  document.body.appendChild(a);
  a.click();
  a.remove();
  // Revoking synchronously can cancel the download in some browsers
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
