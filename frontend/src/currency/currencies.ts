/**
 * Display currencies. Prices are stored and billed in USD only; other currencies are
 * converted at the live rate (GET /api/v1/credits/fx-rates) and shown as approximate.
 */

export type CurrencyCode = "INR" | "USD" | "EUR" | "GBP" | "AED" | "AUD" | "CAD" | "SGD" | "JPY";

export type CurrencyDef = {
  code: CurrencyCode;
  name: string;
  symbol: string;
  locale: string;
  /** Units of this currency per 1 USD: fallback used until live rates load. */
  perUsd: number;
  decimals: number;
};

/** Prices are shown in USD until the visitor picks another currency. */
export const DEFAULT_CURRENCY: CurrencyCode = "USD";

export const CURRENCIES: CurrencyDef[] = [
  { code: "INR", name: "Indian Rupee", symbol: "₹", locale: "en-IN", perUsd: 93.16, decimals: 0 },
  { code: "USD", name: "US Dollar", symbol: "$", locale: "en-US", perUsd: 1, decimals: 0 },
  { code: "EUR", name: "Euro", symbol: "€", locale: "en-IE", perUsd: 0.92, decimals: 0 },
  { code: "GBP", name: "British Pound", symbol: "£", locale: "en-GB", perUsd: 0.77, decimals: 0 },
  { code: "AED", name: "UAE Dirham", symbol: "د.إ", locale: "en-AE", perUsd: 3.67, decimals: 0 },
  { code: "AUD", name: "Australian Dollar", symbol: "A$", locale: "en-AU", perUsd: 1.52, decimals: 0 },
  { code: "CAD", name: "Canadian Dollar", symbol: "C$", locale: "en-CA", perUsd: 1.42, decimals: 0 },
  { code: "SGD", name: "Singapore Dollar", symbol: "S$", locale: "en-SG", perUsd: 1.3, decimals: 0 },
  { code: "JPY", name: "Japanese Yen", symbol: "¥", locale: "ja-JP", perUsd: 160.7, decimals: 0 },
];

export const CURRENCY_BY_CODE: Record<CurrencyCode, CurrencyDef> = Object.fromEntries(
  CURRENCIES.map((c) => [c.code, c]),
) as Record<CurrencyCode, CurrencyDef>;

export function isCurrencyCode(value: string): value is CurrencyCode {
  return value in CURRENCY_BY_CODE;
}

/** Live rates (units per 1 USD) once loaded; the fallback in CURRENCIES until then. */
let liveRates: Record<string, number> = {};

export function setLiveRates(rates: Record<string, number>): void {
  liveRates = rates;
}

function perUsd(code: CurrencyCode): number {
  const live = liveRates[code];
  return typeof live === "number" && live > 0 ? live : CURRENCY_BY_CODE[code].perUsd;
}

export function convertFromUsd(amountUsd: number, code: CurrencyCode): number {
  return amountUsd * perUsd(code);
}

export function formatMoneyFromUsd(
  amountUsd: number | null | undefined,
  code: CurrencyCode,
  options?: { compact?: boolean; forceDecimals?: number },
): string {
  if (amountUsd == null || Number.isNaN(amountUsd)) return "—";
  const def = CURRENCY_BY_CODE[code];
  const converted = convertFromUsd(amountUsd, code);
  // USD is the price list itself: show cents when a price has them ($23.99, $239.90),
  // whole dollars otherwise ($249). Other currencies are display conversions.
  const usdHasCents = code === "USD" && Math.round(Math.abs(converted) * 100) % 100 !== 0;
  const decimals =
    options?.forceDecimals != null
      ? options.forceDecimals
      : amountUsd === 0
        ? 0
        : Math.abs(converted) < 1 || usdHasCents
          ? Math.max(def.decimals, 2)
          : def.decimals;

  // Billed in USD: any other currency is only an approximation at today's rate
  const approx = code !== "USD" && converted !== 0 ? "≈\u00a0" : "";
  try {
    return approx + new Intl.NumberFormat(def.locale, {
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
    return `${approx}${def.symbol}${rounded}`;
  }
}

/**
 * A multiple of a monthly USD price (e.g. annual = 10 × monthly), shown so it is
 * exactly that multiple of the monthly amount displayed in the same currency.
 * Converting the two amounts separately could round differently (₹2,003 × 10 ≠ ₹20,032).
 */
export function formatMultipleOfMonthlyUsd(
  monthlyUsd: number,
  times: number,
  code: CurrencyCode,
): string {
  if (code === "USD") return formatMoneyFromUsd(Math.round(monthlyUsd * times * 100) / 100, code);
  const def = CURRENCY_BY_CODE[code];
  const factor = 10 ** def.decimals;
  const shownMonthly = Math.round(convertFromUsd(monthlyUsd, code) * factor) / factor;
  // Back to USD only so formatMoneyFromUsd converts it to exactly shownMonthly × times
  return formatMoneyFromUsd((shownMonthly * times) / perUsd(code), code);
}
