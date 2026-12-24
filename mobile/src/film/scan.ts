import { clampRim, type Mark, type Rim } from './model.ts';

/**
 * Finds the moments a ball comes to the rim, from a small grey picture of the area around it.
 * The rim and the wall behind it stand still, so what changes there is a ball, or a person.
 * It says when to look, never whether the shot went in. Pure; tested in tests/film-scan.test.ts.
 */

/** Cells per rim width. A ball is about half a rim wide, so it covers around eight cells. */
const PER_RIM = 6;
export const COLS = 23;
export const ROWS = 27;
/** The row the rim is in: more room above it, where the ball comes from. */
export const RIM_ROW = 17;
/** Pictures looked at per second. A ball is near the rim for a third of a second or more. */
export const SCAN_FPS = 30;

/** The area to look at, in fractions of the picture. It may reach past the edges. `aspect` is width / height. */
export function scanArea(rim: Rim, aspect: number): { x: number; y: number; w: number; h: number } {
  const r = clampRim(rim);
  const cell = (2 * r.r) / PER_RIM;
  const cellH = cell * aspect;
  return { x: r.x - (cell * COLS) / 2, y: r.y - cellH * (RIM_ROW + 0.5), w: cell * COLS, h: cellH * ROWS };
}

/** How different a cell must be from what is usually there (0 to 255). */
const CHANGED = 14;
/** The usual picture follows slow changes, such as clouds, over about this long. */
const SETTLE_S = 1.5;
/** More than this much changing at once is the camera or the light, not a ball. */
const TOO_MUCH = 0.5;
const BALL_CELLS = 3;
/** While the camera moves, sharp edges flicker. A cell must change by this share of the step to its neighbours more. */
const EDGE = 0.15;
/** The rim out of view for longer than this ends the shot, and what is usual there is learned again. */
const AWAY_S = 0.5;
/** The first pictures with the rim back are blurred by the turn. Only look again after this long. */
const BACK_S = 0.5;
/** Quieter for this long, and the next one is another shot. A ball bouncing on the rim stays one. */
const APART_S = 1.2;
/** A ball that passed the rim on its way up may be out of sight above it for longer than that. */
const FLIGHT_S = 2;
/** People tap a moment after the ball arrives. Marks made here use the same convention. */
const LAG_S = 0.4;
/** For a mark made by the search: when the ball was first seen at the rim. */
export const seenAt = (t: number): number => Math.max(0, t - LAG_S);

interface Visit {
  first: number;
  last: number;
  /** Pictures with something at the rim, and with something above it. */
  near: number;
  above: number;
  nearAt: number | null;
  /**
   * With the player between the camera and the hoop, the ball passes in front of the rim as it leaves the hand.
   * 'rising' was first seen no more than a rim's width above it, 'up' has since left upwards, and 'down'
   * is the ball arriving.
   */
  way: 'rising' | 'up' | 'down';
}

/** The largest difference between a cell and the ones beside it. */
function step(cells: Float32Array, i: number): number {
  const c = i % COLS;
  const beside = [c > 0 ? i - 1 : -1, c < COLS - 1 ? i + 1 : -1, i - COLS, i + COLS];
  return Math.max(...beside.map((j) => (cells[j] ? Math.abs(cells[j] - cells[i]) : 0)));
}

export class RimScan {
  private usual: Float32Array | null = null;
  private lastT = 0;
  private from = -Infinity;
  private visit: Visit | null = null;
  /** Times to use for marks, in order. */
  readonly found: number[] = [];

  /**
   * One picture: ROWS x COLS grey values, top row first, 0 where the area is outside the picture. `moving` says that the
   * camera moves, and the area with it. Leave out pictures without the rim.
   */
  push(t: number, grid: ArrayLike<number>, moving = false): void {
    if (this.usual && t - this.lastT > AWAY_S) {
      this.close();
      this.usual = null;
      this.from = t + BACK_S;
    }
    if (!this.usual || t < this.from) {
      this.usual = Float32Array.from(grid);
      this.lastT = t;
      return;
    }
    const k = Math.min(1, Math.max(0, t - this.lastT) / SETTLE_S);
    this.lastT = t;
    let all = 0;
    let near = 0;
    let above = 0;
    let aboveRows = 0;
    const mid = (COLS - 1) / 2;
    const before = moving ? this.usual.slice() : this.usual;
    for (let i = 0; i < ROWS * COLS; i++) {
      // Came into the picture, or left it.
      if (!grid[i] || !this.usual[i]) {
        this.usual[i] = grid[i];
        continue;
      }
      const d = grid[i] - this.usual[i];
      this.usual[i] += d * k;
      if (Math.abs(d) < CHANGED || (moving && Math.abs(d) < CHANGED + EDGE * step(before, i))) continue;
      all++;
      const dy = Math.floor(i / COLS) - RIM_ROW;
      const dx = Math.abs((i % COLS) - mid);
      if (dx <= PER_RIM && Math.abs(dy) <= PER_RIM) near++;
      if (dy <= -2) {
        above++;
        aboveRows += dy;
      }
    }
    if (all > TOO_MUCH * ROWS * COLS) {
      // Start again from what is there now, so the change itself is not mistaken for a ball.
      this.usual = Float32Array.from(grid);
      return;
    }
    if (this.visit && t - this.visit.last > (this.visit.way === 'up' ? FLIGHT_S : APART_S)) this.close();
    if (near < BALL_CELLS && above < BALL_CELLS) return;
    const v = (this.visit ??= { first: t, last: t, near: 0, above: 0, nearAt: null, way: above < BALL_CELLS || aboveRows / above > -PER_RIM ? 'rising' : 'down' });
    if (near >= BALL_CELLS) {
      v.near++;
      // Back from above: this is when it reaches the rim.
      if (v.nearAt === null || v.way === 'up') v.nearAt = t;
      if (v.way === 'up') v.way = 'down';
      v.last = t;
    }
    if (above >= BALL_CELLS) {
      v.above++;
      if (near < BALL_CELLS && v.nearAt !== null && v.way === 'rising') v.way = 'up';
      if (v.nearAt === null || v.way === 'up') v.last = t;
    }
  }

  private close() {
    const v = this.visit;
    this.visit = null;
    // Something at the rim that was also above it: a player walking past under it is not a shot.
    if (v && v.nearAt !== null && v.near >= 2 && v.above >= 2) this.found.push(v.nearAt + LAG_S);
  }

  end(): number[] {
    this.close();
    return this.found;
  }
}

/** A shot the search found, and where the rim was then if the camera has moved. */
export interface Found {
  t: number;
  rim?: Rim;
}

/**
 * Adds found shots, without a call, to the ones the player called. A shot already called is not added again.
 * Shots without a call, or with only the app's, came from an earlier search, perhaps with the rim in the wrong place, so
 * this one replaces them. What the player took out stays out.
 */
export function withFound(marks: Mark[], found: Found[], removed: Mark[] = []): Mark[] {
  const out = marks.filter((m) => m.call !== null && m.call !== m.app);
  let id = [...marks, ...removed].reduce((n, m) => Math.max(n, m.id), 0);
  for (const f of found) if (![...out, ...removed].some((m) => Math.abs(m.t - f.t) < 1.5)) out.push({ id: ++id, t: f.t, call: null, ...(f.rim ? { rim: f.rim } : {}) });
  return out.sort((a, b) => a.t - b.t);
}
