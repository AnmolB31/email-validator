import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { fetchCreditsMe, type CreditsMe, type PlanId } from "../api/credits";
import { useAuth } from "../auth/AuthContext";

type CreditsContextValue = {
  balance: number | null;
  plan: PlanId | null;
  plans: CreditsMe["plans"];
  enterprise: CreditsMe["enterprise"];
  comparisonRows: NonNullable<CreditsMe["comparison_rows"]>;
  prices: Record<string, number>;
  packs: CreditsMe["packs"];
  serviceGrants: Record<string, boolean>;
  serviceCatalog: CreditsMe["service_catalog"];
  refundUnknown: boolean;
  planCredits: number;
  planCreditsExpireAt: string | null;
  bulkMaxRows: number | null;
  loading: boolean;
  refresh: () => Promise<void>;
  outOfCredits: boolean;
  hasService: (id: string) => boolean;
};

const CreditsContext = createContext<CreditsContextValue | null>(null);

export function CreditsProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const [data, setData] = useState<CreditsMe | null>(null);
  const [loading, setLoading] = useState(false);
  // True once the first /credits/me request for the current user finished.
  // Without this, a hard refresh on a service page (e.g. /bulk) rendered
  // before grants arrived and redirected the user to /services.
  const [attemptedFor, setAttemptedFor] = useState<unknown>(null);

  const refresh = useCallback(async () => {
    if (!user) {
      setData(null);
      return;
    }
    setLoading(true);
    try {
      const me = await fetchCreditsMe();
      setData(me);
    } catch {
      // keep previous balance on transient errors
    } finally {
      setLoading(false);
      setAttemptedFor(user);
    }
  }, [user]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // Pick up grant changes after admin toggles services (same browser session).
  useEffect(() => {
    if (!user) return;
    function onFocus() {
      void refresh();
    }
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [user, refresh]);

  const value = useMemo(
    () => ({
      balance: data?.balance ?? null,
      plan: data?.plan ?? null,
      plans: data?.plans ?? [],
      enterprise: data?.enterprise ?? null,
      comparisonRows: data?.comparison_rows ?? [],
      prices: data?.prices ?? {},
      packs: data?.packs ?? [],
      serviceGrants: data?.service_grants ?? {},
      serviceCatalog: data?.service_catalog ?? [],
      refundUnknown: data?.refund_unknown ?? true,
      planCredits: data?.plan_credits ?? 0,
      planCreditsExpireAt: data?.plan_credits_expire_at ?? null,
      bulkMaxRows: data?.bulk_max_rows ?? null,
      loading: (loading || (user != null && attemptedFor !== user)) && data == null,
      refresh,
      outOfCredits: data != null && data.balance <= 0,
      hasService: (id: string) => Boolean(data?.service_grants?.[id]),
    }),
    [data, loading, refresh, user, attemptedFor]
  );

  return <CreditsContext.Provider value={value}>{children}</CreditsContext.Provider>;
}

export function useCredits(): CreditsContextValue {
  const ctx = useContext(CreditsContext);
  if (!ctx) throw new Error("useCredits must be used within CreditsProvider");
  return ctx;
}
