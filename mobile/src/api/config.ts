import { Platform } from 'react-native';

/**
 * Backend origin, baked in at bundle time from EXPO_PUBLIC_API_URL.
 *
 * - `same-origin` (or an empty value in a web build): the API is served by the
 *   same host as the web app, so requests use relative URLs (`/api/v1/...`).
 *   This is how the PWA beta is deployed (one container serves both).
 * - Anything else: an absolute origin such as `https://api.example.com`.
 * - Unset in a native build: `http://localhost:8000` (dev default).
 */
function resolveBase(): string {
  const env = process.env.EXPO_PUBLIC_API_URL;
  const value = (env ?? '').trim();
  if (value.toLowerCase() === 'same-origin') return '';
  if (value === '') {
    // An explicitly empty value on web means "same origin"; unset keeps the dev default.
    if (Platform.OS === 'web' && env !== undefined) return '';
    return 'http://localhost:8000';
  }
  return value.replace(/\/+$/, '');
}

/** Backend origin, without trailing slash ('' = same origin as the web app). */
export const API_BASE_URL = resolveBase();
export const API_PREFIX = '/api/v1';
export const API_ROOT = `${API_BASE_URL}${API_PREFIX}`;

/**
 * Media URLs from the API already carry `?t=<token>` and may be relative
 * (`/api/v1/media/...`). Resolve them against the backend origin.
 */
export function resolveMediaUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  if (/^(https?:|data:|blob:|file:)/i.test(url)) return url;
  if (url.startsWith('/')) return `${API_BASE_URL}${url}`;
  return `${API_ROOT}/${url}`;
}
