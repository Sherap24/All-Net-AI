// Rules for videos the player films or picks for themselves, which stay on this phone.
// Pure, so they can be tested in Node: tests/film.test.ts.

export type Call = 'made' | 'missed';
/** What the app made of a shot by itself. 'unsure' leaves it to the player. */
export type AppCall = Call | 'unsure';

/**
 * One shot. `t` is just after the ball reached the rim: when the player tapped, or where the search
 * found it. A found shot has no call until the app or the player makes one.
 */
export interface Mark {
  id: number;
  t: number;
  call: Call | null;
  /** Kept when the player changes the call, so a changed one can always be told apart. Missing if the app never looked. */
  app?: AppCall;
  /** Where the rim is during this shot, if the camera has moved since the player marked it. */
  rim?: Rim;
}

/** The rim as a circle: centre and radius as fractions of the picture's width and height (radius: width). */
export interface Rim {
  x: number;
  y: number;
  r: number;
}

/** What the player was shooting. One per session. */
export type Kind = 'free' | 'close' | 'mid' | 'three' | 'mixed';
export const KINDS: Array<{ value: Kind; label: string }> = [
  { value: 'free', label: 'Free throws' },
  { value: 'close', label: 'Close range' },
  { value: 'mid', label: 'Mid-range' },
  { value: 'three', label: 'Threes' },
  { value: 'mixed', label: 'Mixed' },
];
export const kindLabel = (k: Kind | null): string | null => KINDS.find((x) => x.value === k)?.label ?? null;
export const MAX_SESSION_NOTE = 200;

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
  /** The second of the video in which the rim was marked. It is somewhere else at other times if the camera moves. */
  rimAt: number;
  /** The video was searched for shots with this rim. */
  searched: boolean;
  marks: Mark[];
  /** Shots the app had called and the player took out. They count as changes too. */
  removed: Mark[];
  kind: Kind | null;
  note: string;
  /** The player deleted the video to free up space and kept the results. */
  freed: boolean;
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
  rimAt: 0,
  searched: false,
  marks: [],
  removed: [],
  kind: null,
  note: '',
  freed: false,
});

const positive = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) && v > 0 ? v : null);
const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));

export const MIN_R = 0.01;
export const MAX_R = 0.2;

export function clampRim(r: Rim): Rim {
  return { x: clamp(r.x, 0, 1), y: clamp(r.y, 0, 1), r: clamp(r.r, MIN_R, MAX_R) };
}

function parseRim(raw: unknown): Rim | null {
  const r = raw as Rim | null | undefined;
  return r && [r.x, r.y, r.r].every((v) => typeof v === 'number' && Number.isFinite(v)) ? clampRim({ x: r.x, y: r.y, r: r.r }) : null;
}

const isCall = (v: unknown): v is Call => v === 'made' || v === 'missed';

function parseMarks(raw: unknown): Mark[] {
  const out: Mark[] = [];
  const seen = new Set<number>();
  for (const m of Array.isArray(raw) ? (raw as Mark[]) : []) {
    if (!m || !Number.isInteger(m.id) || seen.has(m.id) || typeof m.t !== 'number' || !(m.t >= 0) || (m.call !== null && !isCall(m.call))) continue;
    seen.add(m.id);
    const rim = parseRim(m.rim);
    out.push({ id: m.id, t: m.t, call: m.call, ...(isCall(m.app) || m.app === 'unsure' ? { app: m.app } : {}), ...(rim ? { rim } : {}) });
  }
  return out.sort((a, b) => a.t - b.t);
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
  out.rim = parseRim(d.rim);
  out.rimAt = positive(d.rimAt) ?? 0;
  out.searched = d.searched === true;
  out.marks = parseMarks(d.marks);
  out.removed = parseMarks(d.removed);
  out.kind = KINDS.find((k) => k.value === d.kind)?.value ?? null;
  out.note = typeof d.note === 'string' ? d.note.slice(0, MAX_SESSION_NOTE) : '';
  out.freed = d.freed === true;
  return out;
}

/** The details as they are saved. Goes through every field of FilmMeta, so a new one cannot be left out. */
export function saveMeta(m: FilmMeta): string {
  const out: Record<string, unknown> = {};
  for (const k of Object.keys(newMeta('', 'camera')) as Array<keyof FilmMeta>) out[k] = m[k];
  return JSON.stringify(out);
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

/** Found by the search, and nobody has looked at it yet. */
export const toCall = (m: Mark): boolean => m.call === null && m.app === undefined;

/** Saves what the app made of a shot. `until` is when the ball was past the rim, so the replay runs that far. */
export function setAppCall(marks: Mark[], id: number, app: AppCall, until: number | null = null): Mark[] {
  return marks
    .map((m) => (m.id === id && toCall(m) ? { ...m, app, call: app === 'unsure' ? null : app, t: Math.max(m.t, until === null ? 0 : until + 0.1) } : m))
    .sort((a, b) => a.t - b.t);
}

/** The player said something else than the app. Settling a shot the app was unsure about is not a change. */
export const isChanged = (m: Mark): boolean => m.call !== null && isCall(m.app) && m.app !== m.call;

/** Takes a shot out. One the app had called is remembered, so taking out misses shows. */
export function removeMark(film: { marks: Mark[]; removed: Mark[] }, id: number): { marks: Mark[]; removed: Mark[] } {
  const gone = film.marks.filter((m) => m.id === id && isCall(m.app));
  return { marks: film.marks.filter((m) => m.id !== id), removed: [...film.removed.filter((m) => m.id !== id), ...gone] };
}

/** Who made the calls, in a sentence. Null when the app made none, because then they are all the player's. */
export function whoCalled({ marks, removed }: { marks: Mark[]; removed: Mark[] }): string | null {
  const byApp = marks.filter((m) => isCall(m.app)).length + removed.length;
  if (!byApp) return null;
  const list = [
    [marks.filter(isChanged).length, 'changed'],
    [removed.length, 'removed'],
    [marks.filter((m) => m.app === undefined && m.call !== null).length, 'added'],
  ].filter(([n]) => n);
  const did = list.map(([n, what]) => `${what} ${n}`);
  const you = did.length > 1 ? `${did.slice(0, -1).join(', ')} and ${did[did.length - 1]}` : did[0];
  return `The app called ${byApp} ${byApp === 1 ? 'shot' : 'shots'}.${you ? ` You ${you}.` : ''}`;
}

export function tally(marks: Mark[]) {
  const made = marks.filter((m) => m.call === 'made').length;
  const called = marks.filter((m) => m.call !== null).length;
  return { made, called, waiting: marks.length - called, shots: marks.length };
}

/** The part of the video to replay for a shot. People tap a moment after the ball is through or off. */
export function shotWindow(t: number, durationS: number): { start: number; end: number } {
  return { start: Math.max(0, t - 3), end: Math.min(durationS > 0 ? durationS : t + 0.7, t + 0.7) };
}

/** The part to save as a clip: the same, and a second longer, so it does not stop on the rim. */
export function clipWindow(t: number, durationS: number): { start: number; end: number } {
  const { start, end } = shotWindow(t, durationS);
  return { start, end: durationS > 0 ? Math.min(durationS, end + 1) : end + 1 };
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
