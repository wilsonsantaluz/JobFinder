import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { apiRequest, setCsrfToken } from "../../api/client";
import type { AuthResultResponse, AuthStateResponse } from "../../api/types";

interface AuthContextValue {
  state: AuthStateResponse | null;
  loading: boolean;
  refresh: () => Promise<void>;
  applyAuthResult: (result: AuthResultResponse) => void;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue>({
  state: null,
  loading: true,
  refresh: async () => {},
  applyAuthResult: () => {},
  logout: async () => {},
});

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthStateResponse | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const data = await apiRequest<AuthStateResponse>("/api/v1/auth/me");
      setCsrfToken(data.csrf_token || "");
      setState(data);
    } catch {
      setState(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const applyAuthResult = useCallback((result: AuthResultResponse) => {
    setCsrfToken(result.csrf_token);
    setState((prev) =>
      prev
        ? { ...prev, user: result.user, csrf_token: result.csrf_token }
        : {
            accounts_enabled: true,
            user: result.user,
            csrf_token: result.csrf_token,
            turnstile_sitekey: "",
            min_password: 6,
            max_password: 200,
            comment_min: 3,
            comment_max: 1000,
          },
    );
  }, []);

  const logout = useCallback(async () => {
    try {
      const res = await apiRequest<{ ok: boolean; csrf_token: string }>("/api/v1/auth/logout", { method: "POST" });
      setCsrfToken(res.csrf_token);
      setState((prev) => (prev ? { ...prev, user: null, csrf_token: res.csrf_token } : prev));
    } catch {
      await refresh();
    }
  }, [refresh]);

  return (
    <AuthContext.Provider value={{ state, loading, refresh, applyAuthResult, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
