import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  CURRENCIES,
  CURRENCY_BY_CODE,
  DEFAULT_CURRENCY,
  convertFromUsd,
  formatMoneyFromUsd,
  isCurrencyCode,
  type CurrencyCode,
  type CurrencyDef,
} from "./currencies";

const STORAGE_KEY = "vali-mail-currency";

type CurrencyContextValue = {
  currency: CurrencyCode;
  currencyDef: CurrencyDef;
  currencies: CurrencyDef[];
  setCurrency: (code: CurrencyCode) => void;
  formatFromUsd: (amountUsd: number | null | undefined, opts?: { forceDecimals?: number }) => string;
  convertFromUsd: (amountUsd: number) => number;
};

const CurrencyContext = createContext<CurrencyContextValue | null>(null);

function readStoredCurrency(): CurrencyCode {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw && isCurrencyCode(raw)) return raw;
  } catch {
    /* ignore */
  }
  return DEFAULT_CURRENCY;
}

export function CurrencyProvider({ children }: { children: ReactNode }) {
  const [currency, setCurrencyState] = useState<CurrencyCode>(() => readStoredCurrency());

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, currency);
    } catch {
      /* ignore */
    }
  }, [currency]);

  const setCurrency = useCallback((code: CurrencyCode) => {
    setCurrencyState(code);
  }, []);

  const formatFromUsd = useCallback(
    (amountUsd: number | null | undefined, opts?: { forceDecimals?: number }) =>
      formatMoneyFromUsd(amountUsd, currency, opts),
    [currency],
  );

  const convert = useCallback((amountUsd: number) => convertFromUsd(amountUsd, currency), [currency]);

  const value = useMemo(
    () => ({
      currency,
      currencyDef: CURRENCY_BY_CODE[currency],
      currencies: CURRENCIES,
      setCurrency,
      formatFromUsd,
      convertFromUsd: convert,
    }),
    [currency, setCurrency, formatFromUsd, convert],
  );

  return <CurrencyContext.Provider value={value}>{children}</CurrencyContext.Provider>;
}

export function useCurrency(): CurrencyContextValue {
  const ctx = useContext(CurrencyContext);
  if (!ctx) throw new Error("useCurrency must be used within CurrencyProvider");
  return ctx;
}
