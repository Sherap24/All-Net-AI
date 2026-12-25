import { apiRoot } from './config';
import type { UploadAllowance } from '../components/capture/uploadRules';
import type {
  AuthResponse,
  CorrectionLabel,
  EventName,
  HoopBox,
  MeSummary,
  PlansResponse,
  Preview,
  SessionDetail,
  SessionSummary,
  Shot,
  SignupBody,
  TrendsResponse,
  User,
} from './types';

export class ApiError extends Error {
  status: number;
  code: string | null;
  feature: string | null;
  constructor(status: number, message: string, code: string | null = null, feature: string | null = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.feature = feature;
  }
  get isProRequired(): boolean {
    return this.status === 403 && this.code === 'pro_required';
  }
  /** Too many requests (rate limit, login lockout, daily upload limit). */
  get isRateLimited(): boolean {
    return this.status === 429;
  }
  /** The app has no server to talk to (see app/server.tsx). */
  get isNoServer(): boolean {
    return this.code === 'no_server';
  }
  /** The analysis queue is full or the server is restarting; retry later. */
  get isServerBusy(): boolean {
    return this.status === 503;
  }
}

/**
 * Friendly text for errors whose body has no usable `detail` (e.g. an HTML
 * page from the proxy) or whose generic text should not reach the user.
 */
export function friendlyMessage(status: number, code: string | null, detail: string | null): string {
  if (status === 0) return "Can't reach the server. Check your connection and try again.";
  if (status === 429) {
    return detail ?? "You're doing that too often. Please wait a minute and try again.";
  }
  if (status === 503 || status === 502 || status === 504) {
    if (code === 'server_busy' && detail) return detail;
    return 'The server is busy right now. Please try again in a few minutes.';
  }
  if (status === 413) {
    return detail ?? 'This video is too large to upload. Trim it or record a shorter clip.';
  }
  if (status === 422 && detail) return detail;
  return detail ?? `Request failed (${status})`;
}

let authToken: string | null = null;
let onUnauthorized: (() => void) | null = null;

export const NO_SERVER_MESSAGE = 'No server is connected yet. Recording and accounts need one.';
export const noServerError = () => new ApiError(0, NO_SERVER_MESSAGE, 'no_server');

export function setAuthToken(token: string | null) {
  authToken = token;
}
export function getAuthToken() {
  return authToken;
}
export function setUnauthorizedHandler(fn: (() => void) | null) {
  onUnauthorized = fn;
}
/** Signs out after a 401, but only if the rejected token is still the one in use. */
export function reportUnauthorized(usedToken: string | null) {
  if (usedToken && usedToken === authToken) onUnauthorized?.();
}

/** Turn FastAPI-ish error bodies into a readable string. */
export function detailToMessage(detail: unknown, fallback: string): string {
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    // FastAPI validation errors: [{loc, msg, type}]
    const msgs = detail
      .map((d) => (d && typeof d === 'object' && 'msg' in d ? String((d as { msg: unknown }).msg) : null))
      .filter(Boolean);
    if (msgs.length) return msgs.join('\n').replace(/^Value error, /gm, '');
  }
  return fallback;
}

export async function parseError(status: number, text: string): Promise<ApiError> {
  let body: Record<string, unknown> | null = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    body = null;
  }
  const code = typeof body?.code === 'string' ? body.code : null;
  const detail = body ? detailToMessage(body.detail, '') || null : null;
  return new ApiError(
    status,
    friendlyMessage(status, code, detail),
    code,
    typeof body?.feature === 'string' ? body.feature : null,
  );
}

type Method = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

export async function request<T>(method: Method, path: string, body?: unknown, opts: { auth?: boolean } = {}): Promise<T> {
  // Address and token are read together, so a token never travels to a server it was not issued by.
  const root = apiRoot();
  const token = opts.auth === false ? null : authToken;
  if (root === null) throw noServerError();
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (token) headers.Authorization = `Bearer ${token}`;
  // Without this a dead connection hangs forever on Android.
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), method === 'GET' ? 20000 : 60000);
  let res: Response;
  let text: string;
  try {
    res = await fetch(`${root}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: ctl.signal,
    });
    text = await res.text();
  } catch {
    throw new ApiError(0, "Can't reach the server. Check your connection and try again.");
  } finally {
    clearTimeout(timer);
  }
  if (!res.ok) {
    const err = await parseError(res.status, text);
    if (res.status === 401) reportUnauthorized(token);
    throw err;
  }
  if (res.status === 204 || !text) return undefined as T;
  try {
    return JSON.parse(text) as T;
  } catch {
    throw new ApiError(res.status, 'Unexpected server response.');
  }
}

export const api = {
  signup: (b: SignupBody) => request<AuthResponse>('POST', '/auth/signup', b, { auth: false }),
  login: (email: string, password: string) =>
    request<AuthResponse>('POST', '/auth/login', { email, password }, { auth: false }),
  me: () => request<User>('GET', '/me'),
  updateMe: (b: { display_name?: string; consent_training?: boolean }) => request<User>('PATCH', '/me', b),
  deleteMe: () => request<void>('DELETE', '/me'),
  plans: () => request<PlansResponse>('GET', '/meta/plans', undefined, { auth: false }),
  /** The time zone decides which day a workout belongs to, so late sessions count for the right streak day. */
  summary: (goal?: number) => request<MeSummary>('GET', `/me/summary?tz=${encodeURIComponent(Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC')}${goal ? `&goal=${goal}` : ''}`),

  sessions: () => request<{ sessions: SessionSummary[] }>('GET', '/sessions'),
  /** Same quota / busy checks as the upload, without sending the video. Throws ApiError (409/413/429/503). */
  uploadCheck: () => request<UploadAllowance>('GET', '/sessions/upload-check'),
  session: (id: string) => request<SessionDetail>('GET', `/sessions/${encodeURIComponent(id)}`),
  preview: (id: string) => request<Preview>('GET', `/sessions/${encodeURIComponent(id)}/preview`),
  analyze: (id: string, hoop: HoopBox | null) =>
    request<SessionDetail>('POST', `/sessions/${encodeURIComponent(id)}/analyze`, { hoop }),
  deleteSession: (id: string) => request<void>('DELETE', `/sessions/${encodeURIComponent(id)}`),

  correct: (id: string, shotId: number, label: CorrectionLabel, note?: string) =>
    request<Shot>('PUT', `/sessions/${encodeURIComponent(id)}/shots/${shotId}/correction`, note ? { label, note } : { label }),
  undoCorrection: (id: string, shotId: number) =>
    request<void>('DELETE', `/sessions/${encodeURIComponent(id)}/shots/${shotId}/correction`),
  reportMissedShot: (id: string, time_s: number, label: 'made' | 'missed') =>
    request<unknown>('POST', `/sessions/${encodeURIComponent(id)}/missed-shot`, { time_s, label }),

  trends: (limit = 30) => request<TrendsResponse>('GET', `/trends?limit=${limit}`),

  event: (name: EventName, props: Record<string, unknown> = {}) => request<void>('POST', '/events', { name, props }),
};

/** Fire-and-forget analytics. Never throws, never blocks the UI. */
export function track(name: EventName, props: Record<string, unknown> = {}) {
  if (!authToken) return;
  api.event(name, props).catch(() => {});
}
