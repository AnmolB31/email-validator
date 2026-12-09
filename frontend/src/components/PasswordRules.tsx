/**
 * Live checklist matching the server's password policy (account_validation.py), which
 * follows NIST SP 800-63B: length counts, forced character mixes don't. The server also
 * refuses passwords from its common-password list; this checks the obvious ones early.
 */
const OBVIOUS = /^(pass(word|w0rd)?|qwerty(uiop)?|letmein|welcome|admin|iloveyou|abc|123|1234|12345)[\d\W_]*$/i;

function isSequenceOrRepeat(p: string): boolean {
  const lower = p.toLowerCase();
  if (new Set(lower).size <= 2) return true;
  const steps = new Set<number>();
  for (let i = 1; i < lower.length; i++) steps.add(lower.charCodeAt(i) - lower.charCodeAt(i - 1));
  return steps.size === 1 && (steps.has(1) || steps.has(-1));
}

export const PASSWORD_RULES: { label: string; test: (p: string) => boolean }[] = [
  { label: "8 to 128 characters", test: (p) => p.length >= 8 && p.length <= 128 },
  { label: "Not a common or easy-to-guess password", test: (p) => p.length > 0 && !OBVIOUS.test(p) && !isSequenceOrRepeat(p) },
];

export function passwordMeetsRules(password: string): boolean {
  return PASSWORD_RULES.every((r) => r.test(password));
}

export function PasswordRules({ password }: { password: string }) {
  return (
    <ul className="grid grid-cols-1 gap-1 text-xs" aria-label="Password requirements">
      {PASSWORD_RULES.map((rule) => {
        const ok = rule.test(password);
        return (
          <li key={rule.label} className={ok ? "text-[var(--ok)]" : "text-[var(--ink-mute)]"}>
            {ok ? "✓" : "•"} {rule.label}
          </li>
        );
      })}
      <li className="text-[var(--ink-mute)]">Tip: a few random words make a strong password that is easy to remember.</li>
    </ul>
  );
}
