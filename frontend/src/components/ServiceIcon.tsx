const stroke = "currentColor";

export function ServiceIcon({
  name,
  className = "h-5 w-5",
}: {
  name: string;
  className?: string;
}) {
  switch (name) {
    case "shield":
      return (
        <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
          <path d="M12 3l8 3v6c0 5-3.5 8.5-8 9-4.5-.5-8-4-8-9V6l8-3z" stroke={stroke} strokeWidth="1.7" />
          <path d="M9 12l2 2 4-4" stroke={stroke} strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      );
    case "score":
      return (
        <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
          <rect x="4" y="4" width="16" height="16" rx="3" stroke={stroke} strokeWidth="1.7" />
          <path d="M8 14h3M13 10h3M8 10h.01M13 14h.01" stroke={stroke} strokeWidth="1.7" strokeLinecap="round" />
        </svg>
      );
    case "finder":
      return (
        <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
          <path d="M4 7h16v10H4V7z" stroke={stroke} strokeWidth="1.7" />
          <path d="M4 7l8 6 8-6" stroke={stroke} strokeWidth="1.7" strokeLinejoin="round" />
          <circle cx="17.5" cy="16.5" r="3" stroke={stroke} strokeWidth="1.7" />
          <path d="M19.7 18.7L21.5 20.5" stroke={stroke} strokeWidth="1.7" strokeLinecap="round" />
        </svg>
      );
    case "activity":
      return (
        <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
          <path d="M5 19V10M10 19V5M15 19v-7M20 19V8" stroke={stroke} strokeWidth="1.7" strokeLinecap="round" />
        </svg>
      );
    case "warmup":
      return (
        <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
          <path
            d="M12 21c3.5 0 6-2.4 6-5.5 0-2.4-1.4-4.2-2.7-5.5.3 2-1 3.2-1 3.2S16 9 13.5 5.5C13 8 11 9.5 11 12c0-2-2.5-3.8-2.5-6C6.5 9 6 12 6 15.5 6 18.6 8.5 21 12 21z"
            stroke={stroke}
            strokeWidth="1.7"
            strokeLinejoin="round"
          />
        </svg>
      );
    case "inbox":
      return (
        <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
          <path d="M4 13l2-7h12l2 7v5H4v-5z" stroke={stroke} strokeWidth="1.7" strokeLinejoin="round" />
          <path d="M4 13h4l2 2h4l2-2h4" stroke={stroke} strokeWidth="1.7" strokeLinejoin="round" />
        </svg>
      );
    case "server":
      return (
        <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
          <rect x="4" y="4" width="16" height="6" rx="1.5" stroke={stroke} strokeWidth="1.7" />
          <rect x="4" y="14" width="16" height="6" rx="1.5" stroke={stroke} strokeWidth="1.7" />
          <path d="M8 7h.01M8 17h.01M12 7h4M12 17h4" stroke={stroke} strokeWidth="1.7" strokeLinecap="round" />
        </svg>
      );
    case "pulse":
      return (
        <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
          <path
            d="M3 12h4l2-5 3 10 2-5h7"
            stroke={stroke}
            strokeWidth="1.7"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      );
    case "dmarc":
      return (
        <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
          <path d="M12 3l8 4v5c0 5-3.4 8.2-8 9-4.6-.8-8-4-8-9V7l8-4z" stroke={stroke} strokeWidth="1.7" />
          <path d="M9.5 12.2l1.8 1.8 3.5-3.8" stroke={stroke} strokeWidth="1.7" strokeLinecap="round" />
        </svg>
      );
    case "pie":
      return (
        <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
          <path d="M12 3a9 9 0 109 9h-9V3z" stroke={stroke} strokeWidth="1.7" strokeLinejoin="round" />
          <path d="M14 3.4A8 8 0 0120.6 10H14V3.4z" stroke={stroke} strokeWidth="1.7" strokeLinejoin="round" />
        </svg>
      );
    default:
      return (
        <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden>
          <circle cx="12" cy="12" r="8" stroke={stroke} strokeWidth="1.7" />
        </svg>
      );
  }
}
