/** Display currencies. Catalog amounts are stored in USD and converted for UI. */

export type CurrencyCode = "INR" | "USD" | "EUR" | "GBP" | "AED" | "AUD" | "CAD" | "SGD" | "JPY";

export type CurrencyDef = {
  code: CurrencyCode;
  name: string;
  symbol: string;
  locale: string;
  /** Units of this currency per 1 USD (POC display rates). */
  perUsd: number;
  decimals: number;
};

export const DEFAULT_CURRENCY: CurrencyCode = "INR";

export const CURRENCIES: CurrencyDef[] = [
  { code: "INR", name: "Indian Rupee", symbol: "₹", locale: "en-IN", perUsd: 83.5, decimals: 0 },
  { code: "USD", name: "US Dollar", symbol: "$", locale: "en-US", perUsd: 1, decimals: 0 },
  { code: "EUR", name: "Euro", symbol: "€", locale: "en-IE", perUsd: 0.92, decimals: 0 },
  { code: "GBP", name: "British Pound", symbol: "£", locale: "en-GB", perUsd: 0.79, decimals: 0 },
  { code: "AED", name: "UAE Dirham", symbol: "د.إ", locale: "en-AE", perUsd: 3.67, decimals: 0 },
  { code: "AUD", name: "Australian Dollar", symbol: "A$", locale: "en-AU", perUsd: 1.53, decimals: 0 },
  { code: "CAD", name: "Canadian Dollar", symbol: "C$", locale: "en-CA", perUsd: 1.36, decimals: 0 },
  { code: "SGD", name: "Singapore Dollar", symbol: "S$", locale: "en-SG", perUsd: 1.34, decimals: 0 },
  { code: "JPY", name: "Japanese Yen", symbol: "¥", locale: "ja-JP", perUsd: 149, decimals: 0 },
];

export const CURRENCY_BY_CODE: Record<CurrencyCode, CurrencyDef> = Object.fromEntries(
  CURRENCIES.map((c) => [c.code, c]),
) as Record<CurrencyCode, CurrencyDef>;

export function isCurrencyCode(value: string): value is CurrencyCode {
  return value in CURRENCY_BY_CODE;
}

export function convertFromUsd(amountUsd: number, code: CurrencyCode): number {
  const def = CURRENCY_BY_CODE[code];
  return amountUsd * def.perUsd;
}

export function formatMoneyFromUsd(
  amountUsd: number | null | undefined,
  code: CurrencyCode,
  options?: { compact?: boolean; forceDecimals?: number },
): string {
  if (amountUsd == null || Number.isNaN(amountUsd)) return "—";
  const def = CURRENCY_BY_CODE[code];
  const converted = convertFromUsd(amountUsd, code);
  const decimals =
    options?.forceDecimals != null
      ? options.forceDecimals
      : amountUsd === 0
        ? 0
        : Math.abs(converted) < 1
          ? Math.max(def.decimals, 2)
          : def.decimals;

  try {
    return new Intl.NumberFormat(def.locale, {
      style: "currency",
      currency: def.code,
      currencyDisplay: "symbol",
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    }).format(converted);
  } catch {
    const rounded = converted.toLocaleString(def.locale, {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    });
    return `${def.symbol}${rounded}`;
  }
}
