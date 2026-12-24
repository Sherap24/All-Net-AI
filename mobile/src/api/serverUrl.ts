// Pure rules for which server the app may talk to and which media it may load.
// No React Native imports: tested with node:test in tests/server-url.test.ts.

export const API_PREFIX = '/api/v1';
const DEV_DEFAULT = 'http://localhost:8000';

export type UrlCheck = { ok: true; origin: string } | { ok: false; message: string };

const bad = (message: string): UrlCheck => ({ ok: false, message });

function validHost(host: string): boolean {
  if (/^\[[0-9a-f:.]+\]$/i.test(host)) return host.includes(':');
  if (host.length > 253) return false;
  const labels = host.split('.');
  if (labels.every((l) => /^\d+$/.test(l))) {
    return labels.length === 4 && labels.every((l) => l.length <= 3 && Number(l) <= 255);
  }
  return labels.every((l) => /^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$/i.test(l));
}

/**
 * Turns what a tester typed into a bare origin (`https://host[:port]`), or says what is wrong.
 * Parsed by hand so the result does not depend on the platform's URL implementation.
 */
export function normalizeServerUrl(input: string, opts: { allowHttp: boolean }): UrlCheck {
  const raw = input.trim();
  if (!raw) return bad('Enter the server address.');
  if (/[\s\\\u0000-\u001f\u007f]/.test(raw)) return bad('The address cannot contain spaces or backslashes.');

  const m = /^([a-z][a-z0-9+.-]*):\/\/(.*)$/i.exec(raw);
  const scheme = m ? m[1].toLowerCase() : 'https';
  const rest = m ? m[2] : raw;
  if (scheme !== 'https' && scheme !== 'http') return bad('The address must start with https://');
  if (scheme === 'http' && !opts.allowHttp) return bad('This app only connects to https:// addresses.');

  if (rest.includes('?')) return bad('Leave out everything after the ? in the address.');
  if (rest.includes('#')) return bad('Leave out everything after the # in the address.');
  const slash = rest.indexOf('/');
  const authority = slash < 0 ? rest : rest.slice(0, slash);
  if (authority.includes('@')) return bad('Leave the user name and password out of the address.');
  if (slash >= 0 && rest.slice(slash) !== '/') return bad(`Use only the server name, without ${rest.slice(slash)}`);

  const hp = /^(\[[^\]]*\]|[^:]*)(?::(\d{1,5}))?$/.exec(authority);
  if (!hp || !validHost(hp[1])) return bad('That is not a valid server address.');
  const port = hp[2] === undefined ? null : Number(hp[2]);
  if (port !== null && (port < 1 || port > 65535)) return bad('That port number is not valid.');
  const isDefault = port === null || port === (scheme === 'https' ? 443 : 80);
  return { ok: true, origin: `${scheme}://${hp[1].toLowerCase()}${isDefault ? '' : `:${port}`}` };
}

/**
 * The server baked in with EXPO_PUBLIC_API_URL. `''` means same origin as the web app, `null` none.
 *
 * `none` is a build without a server on any platform.
 * Web: `same-origin` or an explicitly empty value is the page's own host; unset is the dev default.
 * Native: there is no page host, and localhost is the phone itself, so without a usable address a
 * release build has no server. Development builds fall back to localhost.
 */
export function resolveBuildOrigin(env: string | undefined, opts: { web: boolean; dev: boolean }): string | null {
  const value = (env ?? '').trim();
  if (value.toLowerCase() === 'none') return null;
  if (opts.web) {
    if (value.toLowerCase() === 'same-origin') return '';
    if (value === '') return env !== undefined ? '' : DEV_DEFAULT;
    return value.replace(/\/+$/, '');
  }
  if (value === '' || value.toLowerCase() === 'same-origin') return opts.dev ? DEV_DEFAULT : null;
  const r = normalizeServerUrl(value, { allowHttp: opts.dev });
  return r.ok ? r.origin : null;
}

/** Host for display: `https://api.example.com:8443` -> `api.example.com:8443`. */
export function hostOf(origin: string): string {
  return origin.replace(/^https?:\/\//i, '');
}

/**
 * Media URLs carry a `?t=<token>` and may be relative or absolute. The result always points at
 * `origin` (`''` = the page's own host, given as `pageOrigin`); anything else gives null.
 * The server builds absolute URLs from its own idea of its address, which can be wrong behind a
 * proxy, so a media path under another host is moved onto the server we are connected to.
 */
export function resolveMedia(url: string | null | undefined, origin: string | null, pageOrigin = ''): string | null {
  if (!url || origin === null) return null;
  // Browsers strip tabs and newlines and read `\` as `/`, so either could smuggle in another host.
  if (/[\\\u0000-\u001f\u007f]/.test(url)) return null;

  const abs = /^(https?:\/\/[^/?#]*)([^#]*)/i.exec(url);
  if (abs) {
    const theirs = normalizeServerUrl(abs[1], { allowHttp: true });
    const ours = normalizeServerUrl(origin || pageOrigin, { allowHttp: true });
    if (theirs.ok && ours.ok && theirs.origin === ours.origin) return url;
    return abs[2].startsWith(`${API_PREFIX}/media/`) ? `${origin}${abs[2]}` : null;
  }
  if (/^[a-z][a-z0-9+.-]*:/i.test(url) || url.startsWith('//')) return null;
  return url.startsWith('/') ? `${origin}${url}` : `${origin}${API_PREFIX}/${url}`;
}
