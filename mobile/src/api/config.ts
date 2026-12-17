const raw = process.env.EXPO_PUBLIC_API_URL || 'http://localhost:8000';

/** Backend origin, without trailing slash. */
export const API_BASE_URL = raw.replace(/\/+$/, '');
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
