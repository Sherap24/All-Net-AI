import { API_ROOT } from './config';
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

export function setAuthToken(token: string | null) {
  authToken = token;
}
export function getAuthToken() {
  return authToken;
}
export function setUnauthorizedHandler(fn: (() => void) | null) {
  onUnauthorized = fn;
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
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (opts.auth !== false && authToken) headers.Authorization = `Bearer ${authToken}`;
  let res: Response;
  try {
    res = await fetch(`${API_ROOT}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, "Can't reach the server. Check your connection and try again.");
  }
  const text = await res.text();
  if (!res.ok) {
    const err = await parseError(res.status, text);
    if (res.status === 401 && opts.auth !== false && onUnauthorized) onUnauthorized();
    throw err;
  }
  if (res.status === 204 || !text) return undefined as T;
  return JSON.parse(text) as T;
}

export const api = {
  signup: (b: SignupBody) => request<AuthResponse>('POST', '/auth/signup', b, { auth: false }),
  login: (email: string, password: string) =>
    request<AuthResponse>('POST', '/auth/login', { email, password }, { auth: false }),
  me: () => request<User>('GET', '/me'),
  updateMe: (b: { display_name?: string; consent_training?: boolean }) => request<User>('PATCH', '/me', b),
  deleteMe: () => request<void>('DELETE', '/me'),
  plans: () => request<PlansResponse>('GET', '/meta/plans', undefined, { auth: false }),
  summary: () => request<MeSummary>('GET', '/me/summary'),

  sessions: () => request<{ sessions: SessionSummary[] }>('GET', '/sessions'),
  /** Same quota / busy checks as the upload, without sending the video. Throws ApiError (409/413/429/503). */
  uploadCheck: () => request<{ ok: true }>('GET', '/sessions/upload-check'),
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
