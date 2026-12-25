export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (isNaN(d.getTime())) return '';
  return d.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' });
}

export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (isNaN(d.getTime())) return '';
  return `${fmtDate(iso)} · ${d.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' }).toLowerCase()}`;
}

export function fmtDuration(s: number | null | undefined): string {
  if (s == null || !isFinite(s)) return '–';
  const total = Math.round(s);
  const m = Math.floor(total / 60);
  const sec = total % 60;
  if (m >= 60) return `${Math.floor(m / 60)}h ${m % 60}m`;
  return `${m}:${sec.toString().padStart(2, '0')}`;
}

export function fmtTime(s: number | null | undefined): string {
  if (s == null || !isFinite(s)) return '–';
  const m = Math.floor(s / 60);
  const sec = s - m * 60;
  return `${m}:${sec.toFixed(1).padStart(4, '0')}`;
}

export function fmtPct(p: number | null | undefined): string {
  if (p == null || !isFinite(p)) return '–';
  return `${Math.round(p)}%`;
}

export function fmtConfidence(c: number | null | undefined): string {
  if (c == null || !isFinite(c)) return 'confidence unknown';
  return `${Math.round(c * 100)}% confident`;
}

/** Parse "1:23", "1:23.4" or "83.4" into seconds. */
export function parseTimeInput(v: string): number | null {
  const t = v.trim();
  if (!t) return null;
  const parts = t.split(':');
  if (parts.length > 2) return null;
  const nums = parts.map((p) => Number(p));
  if (nums.some((n) => !isFinite(n) || n < 0)) return null;
  return parts.length === 2 ? nums[0] * 60 + nums[1] : nums[0];
}

export const fmtBytes = (bytes: number): string => (bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(bytes / 1e6))} MB`);
