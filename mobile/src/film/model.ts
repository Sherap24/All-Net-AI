// Rules for videos the player films or picks for themselves, which stay on this phone.
// Pure, so they can be tested in Node: tests/film.test.ts.

export type Call = 'made' | 'missed';

/**
 * One shot. `t` is just after the ball reached the rim: when the player tapped, or where the search
 * found it. A found shot has no call until the player makes one.
 */
export interface Mark {
  id: number;
  t: number;
  call: Call | null;
}

/** The rim as a circle: centre and radius as fractions of the picture's width and height (radius: width). */
export interface Rim {
  x: number;
  y: number;
  r: number;
}

export interface FilmMeta {
  createdAt: string;
  source: 'camera' | 'library';
  /** Proportions of the picture as shown, after any rotation. Null until the video was opened once. */
  width: number | null;
  height: number | null;
  durationS: number | null;
  /** Frames per second in the file. */
  fps: number | null;
  rim: Rim | null;
  /** The video was searched for shots with this rim. */
  searched: boolean;
  marks: Mark[];
}

export interface Size {
  w: number;
  h: number;
}

export const newMeta = (createdAt: string, source: FilmMeta['source']): FilmMeta => ({
  createdAt,
  source,
  width: null,
  height: null,
  durationS: null,
  fps: null,
  rim: null,
  searched: false,
  marks: [],
});

const positive = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) && v > 0 ? v : null);
const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));

export const MIN_R = 0.01;
export const MAX_R = 0.2;

export function clampRim(r: Rim): Rim {
  return { x: clamp(r.x, 0, 1), y: clamp(r.y, 0, 1), r: clamp(r.r, MIN_R, MAX_R) };
}

/** Reads saved details. Damaged parts fall back to "unknown", so a video is never lost to a bad file. */
export function parseMeta(raw: string | null, fallbackDate: string): FilmMeta {
  let d: Record<string, unknown> = {};
  try {
    const v = JSON.parse(raw ?? '');
    if (v && typeof v === 'object' && !Array.isArray(v)) d = v;
  } catch {
    // Keep the defaults.
  }
  const out = newMeta(
    typeof d.createdAt === 'string' && !Number.isNaN(Date.parse(d.createdAt)) ? d.createdAt : fallbackDate,
    d.source === 'library' ? 'library' : 'camera',
  );
  out.width = positive(d.width);
  out.height = positive(d.height);
  out.durationS = positive(d.durationS);
  out.fps = positive(d.fps);
  const rim = d.rim as Rim | null | undefined;
  if (rim && [rim.x, rim.y, rim.r].every((v) => typeof v === 'number' && Number.isFinite(v))) out.rim = clampRim({ x: rim.x, y: rim.y, r: rim.r });
  out.searched = d.searched === true;
  if (Array.isArray(d.marks)) {
    const seen = new Set<number>();
    for (const m of d.marks as Mark[]) {
      if (!m || !Number.isInteger(m.id) || seen.has(m.id) || typeof m.t !== 'number' || !(m.t >= 0) || (m.call !== 'made' && m.call !== 'missed' && m.call !== null)) continue;
      seen.add(m.id);
      out.marks.push({ id: m.id, t: m.t, call: m.call });
    }
    out.marks.sort((a, b) => a.t - b.t);
  }
  return out;
}

/** Marks closer together than this are the same shot, tapped twice. */
export const SAME_SHOT_S = 1;

/** Saves a call at a moment. A second tap on the same shot changes its call instead of adding one. */
export function addMark(marks: Mark[], t: number, call: Call): { marks: Mark[]; id: number } {
  const near = marks.filter((m) => Math.abs(m.t - t) < SAME_SHOT_S).sort((a, b) => Math.abs(a.t - t) - Math.abs(b.t - t))[0];
  if (near) return { marks: setCall(marks, near.id, call), id: near.id };
  const id = marks.reduce((n, m) => Math.max(n, m.id), 0) + 1;
  return { marks: [...marks, { id, t, call }].sort((a, b) => a.t - b.t), id };
}

export const setCall = (marks: Mark[], id: number, call: Call): Mark[] => marks.map((m) => (m.id === id ? { ...m, call } : m));

export function tally(marks: Mark[]) {
  const made = marks.filter((m) => m.call === 'made').length;
  const called = marks.filter((m) => m.call !== null).length;
  return { made, called, waiting: marks.length - called, shots: marks.length };
}

/** The part of the video to replay for a shot. People tap a moment after the ball is through or off. */
export function shotWindow(t: number, durationS: number): { start: number; end: number } {
  return { start: Math.max(0, t - 3), end: Math.min(durationS > 0 ? durationS : t + 0.7, t + 0.7) };
}

/** The next shot without a call: later ones first, then any left earlier. Null when all are called. */
export function nextWaiting(marks: Mark[], t: number): Mark | null {
  return marks.find((m) => m.call === null && m.t > t) ?? marks.find((m) => m.call === null) ?? null;
}

/** "5 of 9 went in, 3 to call". Shots without a call are never counted as misses. */
export function tallyLine(marks: Mark[]): string {
  const { made, called, waiting } = tally(marks);
  if (!called) return waiting ? `${waiting} ${waiting === 1 ? 'shot' : 'shots'} to call` : 'No shots marked yet';
  return `${made} of ${called} went in${waiting ? `, ${waiting} to call` : ''}`;
}

/** The marked shot before or after a moment, or null. */
export function neighbour(marks: Mark[], from: { id: number } | { t: number }, dir: -1 | 1): Mark | null {
  if ('id' in from) return marks[marks.findIndex((m) => m.id === from.id) + dir] ?? null;
  return dir === 1 ? (marks.find((m) => m.t > from.t) ?? null) : ([...marks].reverse().find((m) => m.t < from.t) ?? null);
}

export interface Speed {
  rate: number;
  label: string;
  spoken: string;
}

/**
 * Slow motion only ever shows frames the camera caught. An eighth needs a high-speed clip;
 * on an ordinary one it would be a slideshow.
 */
export function speedsFor(fps: number | null): Speed[] {
  const s = [
    { rate: 1, label: '1x', spoken: 'Normal speed' },
    { rate: 0.5, label: '1/2', spoken: 'Half speed' },
    { rate: 0.25, label: '1/4', spoken: 'Quarter speed' },
  ];
  return fps && fps >= 100 ? [...s, { rate: 0.125, label: '1/8', spoken: 'Eighth speed' }] : s;
}

/** Size of the picture inside a view that shows all of it. */
export function fit(picture: Size, view: Size): Size {
  const aspect = picture.w > 0 && picture.h > 0 ? picture.w / picture.h : 16 / 9;
  const w = Math.min(view.w, view.h * aspect);
  return { w, h: w / aspect };
}

/** The rim takes a fifth of the view's short side, which leaves room to see the ball arrive. */
const RIM_SHARE = 1 / 5;
const MIN_ZOOM = 1.5;
const MAX_ZOOM = 6;

/** Scale and shift that bring the rim close, without showing empty space the picture could fill. */
export function closeUp(rim: Rim, picture: Size, view: Size): { scale: number; x: number; y: number } {
  if (!(view.w > 0 && view.h > 0)) return { scale: 1, x: 0, y: 0 };
  const c = fit(picture, view);
  const scale = clamp((Math.min(view.w, view.h) * RIM_SHARE) / (2 * rim.r * c.w), MIN_ZOOM, MAX_ZOOM);
  const shift = (at: number, content: number, room: number, target: number) => {
    const most = Math.max(0, (content * scale - room) / 2);
    return clamp((target - 0.5) * room - (at - 0.5) * content * scale, -most, most);
  };
  // A little below the middle, because the ball comes from above.
  return { scale, x: shift(rim.x, c.w, view.w, 0.5) || 0, y: shift(rim.y, c.h, view.h, 0.58) || 0 };
}

/** What we ask the encoder for: 1080p at 60 frames, about 150 MB a minute. */
export const RECORD_BITS_PER_S = 20_000_000;
const MAX_RECORD_S = 20 * 60;
/** Left free, so the phone keeps working. */
const SPARE_BYTES = 500_000_000;

/** How long and how big a recording may get with this much free space. Under a minute is not worth starting. */
export function recordLimit(freeBytes: number): { seconds: number; bytes: number } | null {
  const bytes = freeBytes - SPARE_BYTES;
  const seconds = Math.min(MAX_RECORD_S, Math.floor(bytes / (RECORD_BITS_PER_S / 8)));
  return seconds >= 60 ? { seconds, bytes } : null;
}

export function clock(s: number): string {
  const n = Math.max(0, Math.floor(s || 0));
  return `${Math.floor(n / 60)}:${String(n % 60).padStart(2, '0')}`;
}
