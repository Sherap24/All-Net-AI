import AsyncStorage from '@react-native-async-storage/async-storage';
import { Platform } from 'react-native';
import { API_PREFIX, normalizeServerUrl, resolveBuildOrigin, resolveMedia, type UrlCheck } from './serverUrl';

/**
 * Which server the app talks to. The build's EXPO_PUBLIC_API_URL is the default; a tester of
 * a build that has one can save another address in app/server.tsx. See resolveBuildOrigin for what the build value means.
 *
 * Changing the server while signed in goes through useAuth().connectServer / disconnectServer,
 * which sign out first, so one server's token never reaches another.
 */
export interface ServerInfo {
  /** Without trailing slash. '' = same origin as the web app, null = no server. */
  origin: string | null;
  source: 'build' | 'saved' | 'none';
}

const KEY = 'allnet_server_v1';
/** Development builds and the web app may use http://; an installed release may not. */
export const ALLOW_HTTP = Platform.OS === 'web' || __DEV__;

// `process.env.EXPO_PUBLIC_API_URL` must be written out like this: it is replaced at bundle time.
export const BUILD_ORIGIN = resolveBuildOrigin(process.env.EXPO_PUBLIC_API_URL, {
  web: Platform.OS === 'web',
  dev: __DEV__,
});

/**
 * Whether this build has accounts at all. Without a built-in server there is no sign-up, no log-in and
 * no way to connect to a server, and nothing leaves the phone unless the player sends it.
 */
export const ACCOUNTS = BUILD_ORIGIN !== null;

const describe = (saved: string | null): ServerInfo =>
  saved !== null
    ? { origin: saved, source: 'saved' }
    : { origin: BUILD_ORIGIN, source: BUILD_ORIGIN === null ? 'none' : 'build' };

let current = describe(null);
let loading: Promise<void> | null = null;
const listeners = new Set<() => void>();

function set(saved: string | null) {
  current = describe(saved);
  listeners.forEach((l) => l());
}

export function getServer(): ServerInfo {
  return current;
}
export function hasServer(): boolean {
  return current.origin !== null;
}
export function subscribeServer(fn: () => void): () => void {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}
/** Base for API calls, or null when there is no server. */
export function apiRoot(): string | null {
  return current.origin === null ? null : `${current.origin}${API_PREFIX}`;
}

/** Reads the saved address once. AuthProvider awaits this before the first request. */
export function loadServer(): Promise<void> {
  loading ??= (async () => {
    // An address saved by an earlier build stays unused.
    if (!ACCOUNTS) return;
    try {
      const raw = await AsyncStorage.getItem(KEY);
      const r = raw ? checkAddress(raw) : null;
      if (r?.ok) set(r.origin);
    } catch {
      // Storage unavailable: stay on the build's server.
    }
  })();
  return loading;
}

/** Validates typed text under this build's rules. */
export function checkAddress(input: string): UrlCheck {
  return normalizeServerUrl(input, { allowHttp: ALLOW_HTTP });
}

/** Internal to AuthProvider: call useAuth().connectServer instead. `null` goes back to the build's server. */
export async function persistServer(origin: string | null): Promise<void> {
  if (origin === null || origin === BUILD_ORIGIN) {
    await AsyncStorage.removeItem(KEY);
    set(null);
  } else {
    await AsyncStorage.setItem(KEY, origin);
    set(origin);
  }
}

/** Asks `origin` for its health endpoint. Sends no credentials. */
export async function checkHealth(origin: string, timeoutMs = 12000): Promise<{ ok: true } | { ok: false; message: string }> {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  try {
    const res = await fetch(`${origin}${API_PREFIX}/health`, {
      headers: { Accept: 'application/json' },
      credentials: 'omit',
      signal: ctl.signal,
    });
    if (origin && res.url) {
      const landed = /^https?:\/\/[^/?#]*/i.exec(res.url);
      const r = landed ? normalizeServerUrl(landed[0], { allowHttp: true }) : null;
      if (r?.ok && r.origin !== origin) return { ok: false, message: `That address forwards to ${r.origin}. Enter that one instead.` };
    }
    const text = await res.text();
    if (res.status >= 500) return { ok: false, message: `The server answered with an error (${res.status}). Try again in a minute.` };
    let body: { status?: unknown; ok?: unknown } | null = null;
    try {
      body = JSON.parse(text);
    } catch {
      body = null;
    }
    if (res.ok && (body?.status === 'ok' || body?.ok === true)) return { ok: true };
    return { ok: false, message: 'Something answered, but it is not an Airball server.' };
  } catch {
    return {
      ok: false,
      message: ctl.signal.aborted
        ? `No answer after ${Math.round(timeoutMs / 1000)} seconds. It may be starting up, so try once more.`
        : 'No answer from that address. Check the spelling and your connection.',
    };
  } finally {
    clearTimeout(timer);
  }
}

/** Resolves a media URL from the API. Only ever points at the current server; anything else is null. */
export function resolveMediaUrl(url: string | null | undefined): string | null {
  const page = Platform.OS === 'web' && typeof window !== 'undefined' ? window.location.origin : '';
  return resolveMedia(url, current.origin, page);
}
