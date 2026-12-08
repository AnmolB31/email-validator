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
  login as apiLogin,
  logoutServer,
  register as apiRegister,
  type AuthUser,
} from "../api/auth";
import { ApiError, getStoredToken, setStoredToken } from "../api/http";

type AuthContextValue = {
  user: AuthUser | null;
  loading: boolean;
  /** The server could not be reached (or failed) while restoring the session */
  unreachable: boolean;
  isAdmin: boolean;
  login: (email: string, password: string) => Promise<AuthUser>;
  loginWithGoogle: (credential: string) => Promise<AuthUser>;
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

  const login = useCallback(async (email: string, password: string) => {
    const data = await apiLogin(email, password);
    setUser(data.user);
    return data.user;
  }, []);

  const loginWithGoogle = useCallback(async (credential: string) => {
    const data = await googleSignIn(credential);
    if (data.notice) window.sessionStorage.setItem(NOTICE_KEY, data.notice);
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
      register,
      logout,
      refresh,
    }),
    [user, loading, unreachable, login, loginWithGoogle, register, logout, refresh]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
