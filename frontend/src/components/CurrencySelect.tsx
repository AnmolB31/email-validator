import { useCurrency } from "../currency/CurrencyContext";

type Props = {
  className?: string;
  compact?: boolean;
};

export function CurrencySelect({ className = "", compact = false }: Props) {
  const { currency, currencies, setCurrency, currencyDef } = useCurrency();

  return (
    <label
      className={["inline-flex items-center gap-2 text-xs text-[var(--ink-mute)]", className]
        .filter(Boolean)
        .join(" ")}
    >
      {!compact ? (
        <span className="hidden font-semibold uppercase tracking-[0.12em] sm:inline">Currency</span>
      ) : null}
      <select
        className="input !w-auto min-w-[7.5rem] !py-1.5 !text-xs font-semibold"
        value={currency}
        onChange={(e) => setCurrency(e.target.value as typeof currency)}
        aria-label="Display currency"
        title={`Prices shown in ${currencyDef.name}`}
      >
        {currencies.map((c) => (
          <option key={c.code} value={c.code}>
            {c.code} ({c.symbol})
          </option>
        ))}
      </select>
    </label>
  );
}
