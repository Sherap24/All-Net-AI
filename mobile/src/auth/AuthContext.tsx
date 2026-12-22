import AsyncStorage from '@react-native-async-storage/async-storage';
import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { AppState } from 'react-native';
import { api, ApiError, getAuthToken, setAuthToken, setUnauthorizedHandler, track } from '../api/client';
import { BUILD_ORIGIN, getServer, loadServer, persistServer } from '../api/config';
import type { SignupBody, User } from '../api/types';
import { nextDelay } from '../components/capture/backoff';
import { encodeToken, encodeUser, parseToken, parseUser } from './session';
import { clearToken, loadToken, saveToken } from './tokenStorage';

interface AuthState {
  ready: boolean;
  token: string | null;
  /** Last known profile; may be from the previous launch while the server is out of reach. */
  user: User | null;
  signup: (b: SignupBody) => Promise<void>;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
  setUser: (u: User) => void;
  /** Switches to another server (an origin from checkAddress). Signs out if it differs from the current one. */
  connectServer: (origin: string) => Promise<void>;
  /** Forgets the saved server and signs out. The build's own server, if any, takes over. */
  disconnectServer: () => Promise<void>;
}

const Ctx = createContext<AuthState | null>(null);

const USER_KEY = 'allnet_last_user_v1';
/** How long a launch waits for the profile when there is no saved copy to show. */
const BOOT_WAIT_MS = 6000;

// Storage writes run one after another, so a sign-out can't be overtaken by an earlier save.
let tail: Promise<unknown> = Promise.resolve();
function serial(fn: () => Promise<unknown>): Promise<void> {
  const run = tail.then(fn).then(
    () => undefined,
    () => undefined, // Storage trouble must not block the app; the session still works until it closes.
  );
  tail = run;
  return run;
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [ready, setReady] = useState(false);
  const [token, setToken] = useState<string | null>(null);
  const [user, setUserState] = useState<User | null>(null);
  /** The profile on screen has not been confirmed by the server since launch. */
  const [stale, setStale] = useState(false);

  /** Shows and remembers a profile, but only for the session `forToken`. */
  const storeUser = useCallback((u: User, forToken: string | null) => {
    const origin = getServer().origin;
    if (!forToken || getAuthToken() !== forToken || origin === null) return;
    setUserState(u);
    void serial(() => AsyncStorage.setItem(USER_KEY, encodeUser(u, origin)));
  }, []);

  const logout = useCallback(async () => {
    setAuthToken(null);
    setUserState(null);
    setToken(null);
    setStale(false);
    await serial(() => Promise.allSettled([clearToken(), AsyncStorage.removeItem(USER_KEY)]));
  }, []);

  const refreshUser = useCallback(async () => {
    const t = getAuthToken();
    const u = await api.me();
    storeUser(u, t);
    if (getAuthToken() === t) setStale(false);
  }, [storeUser]);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      void logout();
    });
    let cancelled = false;
    (async () => {
      await loadServer();
      const origin = getServer().origin;
      const stored = parseToken(await loadToken(), BUILD_ORIGIN);
      if (stored && stored.origin === origin) {
        setAuthToken(stored.token);
        const saved = parseUser(await AsyncStorage.getItem(USER_KEY).catch(() => null), origin);
        const confirmed = refreshUser().then(
          () => track('app_open'),
          () => {
            // 401 has already signed out. Anything else: stay signed in and keep trying (below).
            if (!cancelled && getAuthToken() === stored.token) setStale(true);
          },
        );
        // A saved profile opens the app at once, online or not. Without one, wait briefly.
        if (!saved) await Promise.race([confirmed, new Promise((r) => setTimeout(r, BOOT_WAIT_MS))]);
        if (!cancelled && getAuthToken() === stored.token) {
          if (saved) setUserState((u) => u ?? saved);
          setToken(stored.token);
        }
      } else if (stored) {
        // Issued by a server we are no longer connected to.
        await logout();
      }
      if (!cancelled) setReady(true);
    })();
    return () => {
      cancelled = true;
      setUnauthorizedHandler(null);
    };
  }, [logout, refreshUser]);

  // Launched offline: refresh when the app comes forward, the browser reconnects, or on a slow timer.
  useEffect(() => {
    if (!token || !stale) return;
    let tries = 0;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    const attempt = () => {
      clearTimeout(timer);
      refreshUser().catch(() => {
        if (!stopped) schedule();
      });
    };
    const schedule = () => {
      clearTimeout(timer);
      timer = setTimeout(attempt, nextDelay(15000, tries++, 300000));
    };
    schedule();
    const sub = AppState.addEventListener('change', (s) => {
      if (s === 'active') attempt();
    });
    const canListen = typeof window !== 'undefined' && typeof window.addEventListener === 'function';
    if (canListen) window.addEventListener('online', attempt);
    return () => {
      stopped = true;
      clearTimeout(timer);
      sub.remove();
      if (canListen) window.removeEventListener('online', attempt);
    };
  }, [token, stale, refreshUser]);

  /** Signs in with `call`, unless the server was changed while it was running. */
  const accept = useCallback(
    async (call: () => Promise<{ token: string; user: User }>) => {
      const origin = getServer().origin;
      const r = await call();
      if (origin === null || getServer().origin !== origin) {
        throw new ApiError(0, 'The server changed while signing in. Try again.');
      }
      setAuthToken(r.token);
      storeUser(r.user, r.token);
      await serial(() => saveToken(encodeToken({ token: r.token, origin })));
      if (getAuthToken() !== r.token) return;
      setStale(false);
      setToken(r.token);
      track('app_open', { first: true });
    },
    [storeUser],
  );

  const signup = useCallback((b: SignupBody) => accept(() => api.signup(b)), [accept]);
  const login = useCallback((email: string, password: string) => accept(() => api.login(email, password)), [accept]);
  const setUser = useCallback((u: User) => storeUser(u, getAuthToken()), [storeUser]);

  const connectServer = useCallback(
    async (origin: string) => {
      const switching = origin !== getServer().origin;
      if (switching) await logout();
      await persistServer(origin);
      // A sign-in that finished in between belongs to the old server.
      if (switching) setAuthToken(null);
    },
    [logout],
  );
  const disconnectServer = useCallback(async () => {
    await logout();
    await persistServer(null);
    setAuthToken(null);
  }, [logout]);

  const value = useMemo(
    () => ({ ready, token, user, signup, login, logout, refreshUser, setUser, connectServer, disconnectServer }),
    [ready, token, user, signup, login, logout, refreshUser, setUser, connectServer, disconnectServer],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthState {
  const v = useContext(Ctx);
  if (!v) throw new Error('useAuth outside AuthProvider');
  return v;
}
