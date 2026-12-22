// Pure helpers for what the app keeps about a signed-in player. Tested in tests/auth-session.test.ts.
import type { User } from '../api/types';

export interface StoredToken {
  token: string;
  /** Server that issued it ('' = same origin on the web). */
  origin: string;
}

export function encodeToken(t: StoredToken): string {
  return JSON.stringify({ v: 1, origin: t.origin, token: t.token });
}

/** Versions before the server could be changed stored the bare token; those belong to `legacyOrigin`. */
export function parseToken(raw: string | null, legacyOrigin: string | null): StoredToken | null {
  if (!raw) return null;
  if (!raw.startsWith('{')) return legacyOrigin === null ? null : { token: raw, origin: legacyOrigin };
  try {
    const o = JSON.parse(raw);
    if (typeof o?.token === 'string' && o.token && typeof o.origin === 'string') return { token: o.token, origin: o.origin };
  } catch {
    // fall through
  }
  return null;
}

/** Copies the profile fields only, so nothing else a server adds is written to plain storage. */
export function encodeUser(u: User, origin: string): string {
  const user: User = {
    id: u.id,
    email: u.email,
    display_name: u.display_name,
    created_at: u.created_at,
    consent_training: u.consent_training,
    plan: u.plan,
    plan_source: u.plan_source,
    trial_ends_at: u.trial_ends_at,
    entitlements: u.entitlements,
  };
  return JSON.stringify({ v: 1, origin, user });
}

export function parseUser(raw: string | null, origin: string): User | null {
  if (!raw) return null;
  try {
    const o = JSON.parse(raw);
    const u = o?.user;
    if (o?.origin !== origin || typeof u?.id !== 'string' || typeof u.email !== 'string') return null;
    return { ...u, display_name: String(u.display_name ?? ''), entitlements: u.entitlements ?? {} } as User;
  } catch {
    return null;
  }
}
