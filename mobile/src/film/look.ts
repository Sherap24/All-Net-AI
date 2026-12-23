import { type Ball, judge, type Look, type Verdict } from './judge.ts';
import { clampRim, type Rim } from './model.ts';

/**
 * What the ball detector is shown, and how its answers are read. The detector takes one square picture; the area
 * around the rim is small, so several moments are laid side by side in it and looked at in one go.
 * Pure; tested in tests/film-judge.test.ts. The Android side is modules/rim-scan/.../BallFinder.kt.
 */

/** Side of the detector's picture, and moments along each side of it. */
export const SIDE = 640;
export const ACROSS = 2;
export const TILE = SIDE / ACROSS;
/** Moments kept per second. Every other one is looked at first, and the rest only if that does not settle it. */
export const LOOK_FPS = 30;
/** The area is this many rim widths across and down, with this much of it above the middle of the rim. */
export const SPAN = 6;
export const ABOVE = 2.6;
/** The search marks a shot when the ball is first near the rim. Look from a little before until it is well past. */
const BEFORE_S = 0.8;
const AFTER_S = 1.6;
/** The least sure the detector may be. Very low, because the ball blurs in the net; judge.ts weeds out the rest. */
export const MIN_SCORE = 0.05;

/** The area to look at, in fractions of the picture as shown. It may reach past the edges. */
export function lookArea(rim: Rim, aspect: number): { x: number; y: number; w: number; h: number } {
  const r = clampRim(rim);
  const wide = 2 * r.r;
  return { x: r.x - (wide * SPAN) / 2, y: r.y - wide * ABOVE * aspect, w: wide * SPAN, h: wide * SPAN * aspect };
}

/** `t` is a mark made by the search, 0.4 s after the ball was first seen at the rim. */
export const lookWindow = (t: number): { from: number; to: number } => ({ from: Math.max(0, t - 0.4 - BEFORE_S), to: t - 0.4 + AFTER_S });

/** Balls as the phone hands them over: which moment, centre and size in fractions of the area, how sure. */
export const FIELDS = 6;

export function toLooks(times: number[], balls: ArrayLike<number>): Look[] {
  const looks: Look[] = times.map((t) => ({ t, balls: [] as Ball[] }));
  for (let i = 0; i + FIELDS <= balls.length; i += FIELDS) {
    const look = looks[balls[i]];
    if (!look || balls[i + 5] < MIN_SCORE) continue;
    // The smaller side: a moving ball is stretched the way it moves.
    look.balls.push({ x: (balls[i + 1] - 0.5) * SPAN, y: balls[i + 2] * SPAN - ABOVE, d: Math.min(balls[i + 3], balls[i + 4]) * SPAN, score: balls[i + 5] });
  }
  for (const l of looks) l.balls.sort((a, b) => b.score - a.score);
  return looks;
}

/** The pictures around one shot, ready to be looked at. */
export interface ShotReader {
  times: number[];
  /** Looks for balls in these moments, given by their place in `times`. FIELDS numbers for each ball. */
  find(moments: number[]): Promise<ArrayLike<number>>;
}

/** Calls one shot. */
export async function callShot({ times, find }: ShotReader): Promise<Verdict> {
  const every = times.map((_, i) => i);
  const half = every.filter((i) => i % 2 === 0);
  const looks = toLooks(times, await find(half));
  const quick = judge(half.map((i) => looks[i]));
  if (quick.call || half.length === every.length) return quick;
  const rest = toLooks(times, await find(every.filter((i) => i % 2 === 1)));
  return judge(looks.map((l, i) => (i % 2 ? rest[i] : l)));
}
