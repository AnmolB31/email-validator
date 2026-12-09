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
  fetchMe,
  googleSignIn,
  isMfaChallenge,
  login as apiLogin,
  logoutServer,
  register as apiRegister,
  verifyMfa,
  type AuthUser,
  type MfaChallenge,
} from "../api/auth";
import { ApiError, getStoredToken, setStoredToken } from "../api/http";

type AuthContextValue = {
  user: AuthUser | null;
  loading: boolean;
  /** The server could not be reached (or failed) while restoring the session */
  unreachable: boolean;
  isAdmin: boolean;
  /** Resolves to the challenge instead of a user when the account uses two-step sign-in */
  login: (email: string, password: string, captchaToken?: string | null) => Promise<AuthUser | MfaChallenge>;
  loginWithGoogle: (credential: string) => Promise<AuthUser | MfaChallenge>;
  completeMfa: (mfaToken: string, code: string) => Promise<AuthUser>;
  register: (
    email: string,
    username: string,
    password: string,
    fullName: string,
    captchaToken?: string | null
  ) => Promise<AuthUser>;
  logout: () => void;
  refresh: () => Promise<void>;
};

/** sessionStorage key for a one-time message shown after sign-in */
export const NOTICE_KEY = "vali_mail_notice";

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);
  const [unreachable, setUnreachable] = useState(false);

  const refresh = useCallback(async () => {
    const token = getStoredToken();
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const me = await fetchMe();
      setUser(me);
      setUnreachable(false);
    } catch (err) {
      // Only a rejected session signs the user out. A server that is down, failing or
      // answering oddly keeps the session, and the page says so instead.
      if (err instanceof ApiError && err.status >= 400 && err.status < 500) {
        setStoredToken(null);
        setUser(null);
      } else {
        setUnreachable(true);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const login = useCallback(async (email: string, password: string, captchaToken?: string | null) => {
    const data = await apiLogin(email, password, captchaToken);
    if (isMfaChallenge(data)) return data;
    setUser(data.user);
    return data.user;
  }, []);

  const loginWithGoogle = useCallback(async (credential: string) => {
    const data = await googleSignIn(credential);
    if (isMfaChallenge(data)) return data;
    if (data.notice) window.sessionStorage.setItem(NOTICE_KEY, data.notice);
    setUser(data.user);
    return data.user;
  }, []);

  const completeMfa = useCallback(async (mfaToken: string, code: string) => {
    const data = await verifyMfa(mfaToken, code);
    setUser(data.user);
    return data.user;
  }, []);

  const register = useCallback(
    async (email: string, username: string, password: string, fullName: string, captchaToken?: string | null) => {
      const data = await apiRegister(email, username, password, fullName, captchaToken);
      setUser(data.user);
      return data.user;
    },
    []
  );

  const logout = useCallback(() => {
    void logoutServer().finally(() => {
      setStoredToken(null);
      setUser(null);
    });
  }, []);

  const value = useMemo(
    () => ({
      user,
      loading,
      unreachable,
      isAdmin: user?.role === "admin",
      login,
      loginWithGoogle,
      completeMfa,
      register,
      logout,
      refresh,
    }),
    [user, loading, unreachable, login, loginWithGoogle, completeMfa, register, logout, refresh]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
