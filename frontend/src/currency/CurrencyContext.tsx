import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { fetchFxRates } from "../api/credits";
import {
  CURRENCIES,
  CURRENCY_BY_CODE,
  DEFAULT_CURRENCY,
  convertFromUsd,
  formatMoneyFromUsd,
  setLiveRates,
  type CurrencyCode,
  type CurrencyDef,
} from "./currencies";

const RATES_KEY = "vali-mail-fx-rates";

type CurrencyContextValue = {
  currency: CurrencyCode;
  currencyDef: CurrencyDef;
  currencies: CurrencyDef[];
  setCurrency: (code: CurrencyCode) => void;
  formatFromUsd: (amountUsd: number | null | undefined, opts?: { forceDecimals?: number }) => string;
  convertFromUsd: (amountUsd: number) => number;
};

const CurrencyContext = createContext<CurrencyContextValue | null>(null);

/** Prices always start in USD: drop currency choices that earlier versions saved. */
function startCurrency(): CurrencyCode {
  try {
    localStorage.removeItem("vali-mail-currency");
    localStorage.removeItem("vali-mail-currency-choice");
  } catch {
    /* ignore */
  }
  return DEFAULT_CURRENCY;
}

/** Last live rates seen, so a reload shows them before the server answers. */
function loadCachedRates(): void {
  try {
    const raw = localStorage.getItem(RATES_KEY);
    if (raw) setLiveRates(JSON.parse(raw));
  } catch {
    /* ignore */
  }
}

export function CurrencyProvider({ children }: { children: ReactNode }) {
  const [currency, setCurrencyState] = useState<CurrencyCode>(startCurrency);
  // Bumped when live rates arrive, so every formatted price re-renders with them
  const [ratesVersion, setRatesVersion] = useState(() => (loadCachedRates(), 0));

  useEffect(() => {
    let active = true;
    fetchFxRates()
      .then(({ rates }) => {
        if (!active) return;
        setLiveRates(rates);
        setRatesVersion((v) => v + 1);
        try {
          localStorage.setItem(RATES_KEY, JSON.stringify(rates));
        } catch {
          /* ignore */
        }
      })
      .catch(() => {
        /* keep cached or built-in rates */
      });
    return () => {
      active = false;
    };
  }, []);

  // A picked currency lasts for this visit only; every page load starts in USD.
  const setCurrency = useCallback((code: CurrencyCode) => {
    setCurrencyState(code);
  }, []);

  const formatFromUsd = useCallback(
    (amountUsd: number | null | undefined, opts?: { forceDecimals?: number }) =>
      formatMoneyFromUsd(amountUsd, currency, opts),
    [currency, ratesVersion],
  );

  const convert = useCallback(
    (amountUsd: number) => convertFromUsd(amountUsd, currency),
    [currency, ratesVersion],
  );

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
