import { useState } from "react";
import { NOTICE_KEY } from "../auth/AuthContext";

/** One-time message saved at sign-in (e.g. "account linked to Google"). */
export function SignInNotice() {
  const [notice, setNotice] = useState<string | null>(() => {
    const value = window.sessionStorage.getItem(NOTICE_KEY);
    if (value) window.sessionStorage.removeItem(NOTICE_KEY);
    return value;
  });

  if (!notice) return null;
  return (
    <div className="alert alert-info mb-6 flex items-start justify-between gap-4" role="status">
      <span>{notice}</span>
      <button
        type="button"
        className="shrink-0 text-xs font-semibold hover:underline"
        onClick={() => setNotice(null)}
        aria-label="Dismiss"
      >
        Dismiss
      </button>
    </div>
  );
}
