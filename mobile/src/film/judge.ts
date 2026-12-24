import type { Call } from './model.ts';

/**
 * Decides make, miss or "not sure" from where the ball was seen around the rim. The same rules as the
 * server's src/analysis/make_miss_detector.py (_judge_rim_box), with two differences: distances are in rim widths
 * instead of pixels, so any video size works, and there is no player tracking, so a shot is a ball that
 * was seen coming down from above the rim. Pure; tested in tests/film-judge.test.ts.
 */

/** A ball in one picture. x and y are its centre from the middle of the rim, in rim widths, y down. d is its size. */
export interface Ball {
  x: number;
  y: number;
  d: number;
  score: number;
}
/** One picture that was looked at, with every ball seen in it, surest first. */
export interface Look {
  t: number;
  balls: Ball[];
}
export type Why = 'through' | 'outside' | 'bounced-off' | 'no-ball' | 'no-descent' | 'edge' | 'not-from-above' | 'hidden' | 'jump' | 'unclear';
/** `call` is null when the player should decide. */
export interface Verdict {
  call: Call | null;
  why: Why;
  /** When the ball was below the rim, or null. */
  t: number | null;
}

/** Height of a rim seen from the side, as a share of its width, when only a circle was marked. */
const RIM_H = 0.4;
const TOP = -RIM_H / 2;
const BOTTOM = RIM_H / 2;
/** A made ball's centre stays this many ball sizes inside each end of the rim. */
const INSIDE = 0.25;
const USUAL_BALL = 0.52;
const NEAR = 2.2;
/** The ball may be out of sight, in the net or behind the rim, for this long in all. */
const HIDDEN_S = 0.13;
/** Rim widths a second. Slower than this is not falling. */
const FALLING = 1.2;
const JITTER = 0.075;
/** A ball cannot cross more than this many rim widths in a second. */
const FASTEST = 36;
/** A ball fainter than this only counts between two surer ones, this near the line between them. */
const SURE = 0.15;
const ON_THE_WAY = 0.3;
/** A faint one that is this near the same place in this share of the pictures is a part of the hoop. */
const STUCK = 0.1;
const STUCK_PART = 0.2;
/** Longest hole that counts as having followed the ball past the rim. */
const FOLLOWED_S = 0.07;
const CLEAR = 0.65;
const CLEAR_S = 0.3;
const ENOUGH = 3;
/**
 * A net holds the ball back. One that fell past the rim on the outside is already faster than this just below it,
 * even if it had come to rest on the rim first.
 */
const NET_SPEED = 3.8;
const NET_FROM = 0.35;
const NET_TO = 1.25;
const NET_S = 0.1;
/** In the net it can be out of sight for longer, and swing out past the end of the rim. */
const NET_HIDDEN_S = 0.35;
const NET_REACH = 0.75;
/** A ball that came off the rim and is this far to the side, still moving away, is not going in. */
const GONE = 1.8;

interface Point {
  t: number;
  x: number;
  y: number;
  d: number;
}

const near = (p: { x: number; y: number }) => Math.hypot(p.x, p.y) <= NEAR;
const slope = (a: Point, b: Point) => (b.y - a.y) / Math.max(b.t - a.t, 1e-3);

/**
 * The path of one ball: the surest in each picture, unless it could not have got there in time. Where that leaves a hole,
 * fainter ones count if they lie on the way from one side of the hole to the other. In the net a ball is often faint.
 */
export function follow(looks: Look[]): { path: Point[]; jumps: Point[] } {
  const path: Point[] = [];
  const jumps: Point[] = [];
  const stuck = (b: Ball) => looks.filter((l) => l.balls.some((q) => q.score < SURE && Math.hypot(q.x - b.x, q.y - b.y) <= STUCK)).length > Math.max(3, looks.length * STUCK_PART);
  for (const { t, balls } of looks) {
    const b = balls[0];
    if (!b || b.score < SURE) continue;
    const last = path[path.length - 1];
    const p = { t, x: b.x, y: b.y, d: b.d };
    if (last && Math.hypot(p.x - last.x, p.y - last.y) > FASTEST * (t - last.t)) jumps.push(p);
    else path.push(p);
  }
  const have = new Set(path.map((p) => p.t));
  for (const { t, balls } of looks) {
    if (have.has(t)) continue;
    const i = path.findIndex((p) => p.t > t);
    if (i < 1) continue;
    const [a, b] = [path[i - 1], path[i]];
    const fits = balls.filter((q) => between(a, b, { t, ...q }) && !(q.score < SURE && stuck(q)));
    if (fits.length) path.splice(i, 0, { t, x: fits[0].x, y: fits[0].y, d: fits[0].d });
  }
  return { path, jumps };
}

/** Close to the straight line from a to b, not past either end, and reachable from both. */
function between(a: Point, b: Point, p: Point): boolean {
  const [dx, dy] = [b.x - a.x, b.y - a.y];
  const long = dx * dx + dy * dy;
  const along = long ? ((p.x - a.x) * dx + (p.y - a.y) * dy) / long : 0;
  const off = Math.hypot(p.x - a.x - along * dx, p.y - a.y - along * dy);
  return along >= 0 && along <= 1 && off <= ON_THE_WAY && [a, b].every((q) => Math.hypot(p.x - q.x, p.y - q.y) <= FASTEST * Math.abs(p.t - q.t));
}

const median = (v: number[]) => [...v].sort((a, b) => a - b)[Math.floor(v.length / 2)];

export function judge(looks: Look[]): Verdict {
  const { path, jumps } = follow(looks);
  const say = (call: Call | null, why: Why, t: number | null = null): Verdict => ({ call, why, t });
  const close = path.filter(near);
  if (close.length < ENOUGH) return say(null, 'no-ball');

  const seen = median(close.map((p) => p.d));
  const size = seen >= 0.15 && seen <= 1 ? seen : USUAL_BALL;
  const half = size / 2;
  const below = BOTTOM + Math.max(RIM_H / 4, half);
  const madeHalf = 0.5 - Math.min(INSIDE * size, 0.35);
  const step = Math.max(1 / 120, median(looks.slice(1).map((l, i) => l.t - looks[i].t)));
  const hole = (a: Point, b: Point) => Math.max(0, b.t - a.t - step);
  const jumped = (from: number, to: number) => jumps.some((j) => near(j) && j.t >= from - 3 * step && j.t <= to + 3 * step);

  // The way up does not count: start from the highest point before the ball first falls below the rim.
  let top = 0;
  let reached = false;
  for (let i = 0; i < path.length; i++) {
    if (path[i].y <= BOTTOM) reached = true;
    if (reached && path[i].y > below) break;
    if (path[i].y < path[top].y) top = i;
  }
  // Where it left: the first point below the rim after it was at rim height. Bounces before that are fine.
  let exit = -1;
  let high = -1;
  for (let i = top; i < path.length; i++) {
    if (path[i].y <= BOTTOM) {
      if (near(path[i])) high = i;
    } else if (high >= 0 && path[i].y > below) {
      exit = i;
      break;
    }
  }
  if (exit < 0) {
    const end = path.slice(-4);
    const side = Math.sign(end[end.length - 1].x);
    const leaving = end.length === 4 && end.every((p, i) => p.x * side > (i ? end[i - 1].x * side : 1)) && end[3].x * side > GONE;
    // Seen at the rim, then followed all the way out.
    const at = path.findLastIndex((p, i) => i >= top && Math.hypot(p.x, p.y) < 1);
    const whole = at >= 0 && path.slice(at, -1).every((p, i) => hole(p, path[at + i + 1]) <= FOLLOWED_S);
    return leaving && whole && !jumped(path[at].t, end[3].t) ? say('missed', 'bounced-off', end[3].t) : say(null, 'no-descent');
  }
  const last = path.slice(0, exit).findLastIndex((p) => p.y <= BOTTOM);
  const out = path[exit];

  const drop: Point[] = [];
  for (let i = exit; i >= 0 && path[i].y >= NET_FROM; i--) drop.unshift(path[i]);
  for (let i = exit + 1; i < path.length && path[i].y <= NET_TO; i++) drop.push(path[i]);
  const end = drop[drop.length - 1];
  const net = drop.length > 2 && end.t - drop[0].t >= NET_S && Math.abs(drop[0].x) <= NET_REACH && slope(drop[0], end) < NET_SPEED;

  if (Math.abs(out.x) > 0.5 && !net) {
    if (jumped(path[last].t, out.t)) return say(null, 'jump');
    for (let i = last; i < exit; i++) {
      const [p, q] = [path[i], path[i + 1]];
      // Out of sight for longer is fine while it is clear of the rim on the same side before and after.
      const clear = p.x * q.x > 0 && Math.min(Math.abs(p.x), Math.abs(q.x)) > CLEAR;
      if (hole(p, q) > (clear ? CLEAR_S : FOLLOWED_S)) return say(null, 'hidden');
    }
    return say('missed', 'outside', out.t);
  }
  if (Math.abs(out.x) > madeHalf && !net) return say(null, 'edge');

  let cross = -1;
  for (let i = top; i < exit; i++) if (path[i].y < TOP && path[i + 1].y >= TOP && slope(path[i], path[i + 1]) >= FALLING) cross = i;
  if (cross < 0) return say(null, 'not-from-above');
  const a = path[cross];
  const b = path[cross + 1];
  const xTop = a.x + ((TOP - a.y) / (b.y - a.y)) * (b.x - a.x);
  if (Math.abs(xTop) > madeHalf) return say(null, 'edge');

  // It was clearly above the rim just before, and coming down.
  let above = false;
  for (let i = cross; i >= 0; i--) {
    if (path[i].y < TOP - half) {
      above = true;
      break;
    }
    if (i === 0 || hole(path[i - 1], path[i]) > HIDDEN_S || path[i - 1].y > path[i].y + JITTER) break;
  }
  if (!above) return say(null, 'not-from-above');
  if (jumped(a.t, out.t)) return say(null, 'jump');

  const reach = net ? NET_REACH : 0.5;
  const most = net ? NET_HIDDEN_S : HIDDEN_S;
  let hidden = 0;
  for (let i = cross; i < exit; i++) {
    const p = path[i];
    const q = path[i + 1];
    const h = hole(p, q);
    if (q.y < p.y - JITTER) return say(null, 'unclear');
    if (i + 1 < exit && Math.abs(q.x) > 0.5 + half) return say(null, 'unclear');
    if (h > step / 2) {
      hidden += h;
      const before = path[i - 1];
      if (!before || slope(before, p) < FALLING || Math.abs(p.x) > reach || Math.abs(q.x) > reach) return say(null, 'hidden');
    }
  }
  if (hidden > most + step / 2) return say(null, 'hidden');
  if (slope(a, out) < FALLING) return say(null, 'unclear');
  return say('made', 'through', out.t);
}
