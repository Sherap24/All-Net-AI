import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { api, setAuthToken, setUnauthorizedHandler, track } from '../api/client';
import type { SignupBody, User } from '../api/types';
import { clearToken, loadToken, saveToken } from './tokenStorage';

interface AuthState {
  ready: boolean;
  token: string | null;
  user: User | null;
  signup: (b: SignupBody) => Promise<void>;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
  setUser: (u: User) => void;
}

const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [ready, setReady] = useState(false);
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<User | null>(null);

  const logout = useCallback(async () => {
    setAuthToken(null);
    await clearToken();
    setUser(null);
    setToken(null);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      void logout();
    });
    let cancelled = false;
    (async () => {
      const t = await loadToken();
      if (t) {
        setAuthToken(t);
        try {
          const u = await api.me();
          if (!cancelled) {
            setUser(u);
            setToken(t);
            track('app_open');
          }
        } catch (e) {
          // 401 -> handler clears it. Network errors: keep the token so offline launch still lands in-app.
          if (!cancelled && (e as { status?: number }).status !== 401) setToken(t);
        }
      }
      if (!cancelled) setReady(true);
    })();
    return () => {
      cancelled = true;
      setUnauthorizedHandler(null);
    };
  }, [logout]);

  const accept = useCallback(async (t: string, u: User) => {
    setAuthToken(t);
    await saveToken(t);
    setUser(u);
    setToken(t);
    track('app_open', { first: true });
  }, []);

  const signup = useCallback(
    async (b: SignupBody) => {
      const r = await api.signup(b);
      await accept(r.token, r.user);
    },
    [accept],
  );

  const login = useCallback(
    async (email: string, password: string) => {
      const r = await api.login(email, password);
      await accept(r.token, r.user);
    },
    [accept],
  );

  const refreshUser = useCallback(async () => {
    const u = await api.me();
    setUser(u);
  }, []);

  const value = useMemo(
    () => ({ ready, token, user, signup, login, logout, refreshUser, setUser }),
    [ready, token, user, signup, login, logout, refreshUser],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthState {
  const v = useContext(Ctx);
  if (!v) throw new Error('useAuth outside AuthProvider');
  return v;
}
