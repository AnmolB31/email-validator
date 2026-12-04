/** Inline logo so it always renders crisply (no broken external SVG path). */
export function Logo({ className = "h-8 w-8" }: { className?: string }) {
  return (
    <svg
      className={className}
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      role="img"
      aria-label="Vali-Mail"
    >
      <rect width="64" height="64" rx="16" fill="var(--accent)" />
      <path
        d="M13 23h38v20H13V23Z"
        stroke="#FFFFFF"
        strokeWidth="2.5"
        strokeLinejoin="round"
      />
      <path
        d="M13 23l19 13 19-13"
        stroke="#FFFFFF"
        strokeWidth="2.5"
        strokeLinejoin="round"
      />
      <circle cx="47" cy="17" r="10" fill="#1F6F5C" />
      <path
        d="M43.2 17.2l2.4 2.4 4.8-5"
        stroke="#FFFFFF"
        strokeWidth="2.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
