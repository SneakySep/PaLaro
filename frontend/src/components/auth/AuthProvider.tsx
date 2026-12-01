"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  activate as apiActivate,
  ApiError,
  getMe,
  login as apiLogin,
  logout as apiLogout,
  verifyTwoFactorLogin,
} from "@/lib/api";
import type { Account } from "@/lib/types";
import { isPublicPath } from "@/lib/public-routes";

export class TwoFactorChallenge extends Error {
  readonly challengeToken: string;

  constructor(challengeToken: string) {
    super("Two-factor authentication required.");
    this.name = "TwoFactorChallenge";
    this.challengeToken = challengeToken;
  }
}

export interface AuthIssue {
  status: number;
  code: string | null;
  message: string;
}

interface AuthContextValue {
  user: Account | null;
  loading: boolean;
  issue: AuthIssue | null;
  isAdmin: boolean;
  login: (email: string, password: string) => Promise<Account>;
  verifyTwoFactor: (challengeToken: string, code: string) => Promise<Account>;
  activateAccount: (token: string, password: string) => Promise<Account>;
  logout: () => Promise<void>;
  refresh: () => Promise<Account | null>;
  setUser: (user: Account | null) => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function toIssue(error: unknown): AuthIssue {
  if (error instanceof ApiError) {
    return {
      status: error.status,
      code: error.code,
      message: error.message,
    };
  }
  return {
    status: 0,
    code: "network_error",
    message: "Could not reach the PaLaro API. Check your connection.",
  };
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUserState] = useState<Account | null>(null);
  const [loading, setLoading] = useState(true);
  const [issue, setIssue] = useState<AuthIssue | null>(null);
  const started = useRef(false);

  const setUser = useCallback((next: Account | null) => {
    setUserState(next);
    if (next) setIssue(null);
  }, []);

  const refresh = useCallback(async (): Promise<Account | null> => {
    try {
      const response = await getMe();
      setUserState(response.user);
      setIssue(null);
      return response.user;
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        setUserState(null);
        setIssue(null);
        return null;
      }
      setUserState(null);
      setIssue(toIssue(error));
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    // Public pages do not need a session probe. Only probe there when a CSRF
    // cookie suggests this browser may already be signed in.
    const path = window.location.pathname;
    const isPublic = isPublicPath(path);
    const hasCsrf = document.cookie
      .split(";")
      .some((chunk) => chunk.trim().startsWith("palaro_csrf="));
    if (isPublic && !hasCsrf) {
      queueMicrotask(() => setLoading(false));
      return;
    }
    queueMicrotask(() => {
      void refresh();
    });
  }, [refresh]);

  useEffect(() => {
    const handleUnauthorized = () => {
      setUserState(null);
      setIssue(null);
    };
    window.addEventListener("palaro:unauthorized", handleUnauthorized);
    return () =>
      window.removeEventListener("palaro:unauthorized", handleUnauthorized);
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const response = await apiLogin(email, password);
    if ("two_factor_required" in response) {
      throw new TwoFactorChallenge(response.challenge_token);
    }
    setUserState(response.user);
    setIssue(null);
    setLoading(false);
    return response.user;
  }, []);

  const verifyTwoFactor = useCallback(
    async (challengeToken: string, code: string) => {
      const response = await verifyTwoFactorLogin(challengeToken, code);
      setUserState(response.user);
      setIssue(null);
      setLoading(false);
      return response.user;
    },
    []
  );

  const activateAccount = useCallback(
    async (token: string, password: string) => {
      const response = await apiActivate(token, password);
      setUserState(response.user);
      setIssue(null);
      setLoading(false);
      return response.user;
    },
    []
  );

  const logout = useCallback(async () => {
    try {
      await apiLogout();
    } catch {
      // A stale or revoked session is already signed out; clear locally.
    } finally {
      setUserState(null);
      setIssue(null);
      setLoading(false);
    }
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      loading,
      issue,
      isAdmin: user?.role === "admin",
      login,
      verifyTwoFactor,
      activateAccount,
      logout,
      refresh,
      setUser,
    }),
    [
      user,
      loading,
      issue,
      login,
      verifyTwoFactor,
      activateAccount,
      logout,
      refresh,
      setUser,
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) {
    throw new Error("useAuth must be used inside <AuthProvider>");
  }
  return value;
}
