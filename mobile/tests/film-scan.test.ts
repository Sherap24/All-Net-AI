import assert from 'node:assert/strict';
import { test } from 'node:test';
import { COLS, RIM_ROW, RimScan, ROWS, scanArea, withFound } from '../src/film/scan.ts';

type Thing = (t: number) => { x: number; y: number; r: number } | null;
/** Runs the search on drawn pictures. Positions are in cells; the rim is at column 11, row RIM_ROW. */
function run(seconds: number, things: Thing[], light: (t: number) => number = () => 0): number[] {
  const scan = new RimScan();
  for (let f = 0; f < seconds * 30; f++) {
    const t = f / 30;
    const g = new Float32Array(ROWS * COLS).fill(120 + light(t));
    for (const thing of things) {
      const p = thing(t);
      if (!p) continue;
      for (let i = 0; i < g.length; i++) if (Math.hypot((i % COLS) - p.x, Math.floor(i / COLS) - p.y) < p.r) g[i] = 180;
    }
    scan.push(t, g);
  }
  return scan.end();
}
/** Drops through the rim at `at`, from the top left. */
const shot = (at: number): Thing => (t) => (Math.abs(t - at) < 0.8 ? { x: 11 + (t - at) * 10, y: RIM_ROW + (t - at) * 28, r: 1.7 } : null);

test('one mark for each ball that reaches the rim', () => {
  const found = run(20, [shot(3), shot(8), shot(14)]);
  assert.equal(found.length, 3);
  [3, 8, 14].forEach((at, i) => assert.ok(found[i] > at - 0.1 && found[i] < at + 0.8, `${found[i]} for ${at}`));
});

test('a ball bouncing on the rim is one shot', () => {
  const bounce: Thing = (t) => (t > 3 && t < 5 ? { x: 11, y: RIM_ROW - 1.5 - 5 * Math.abs(Math.sin((t - 3) * 4)), r: 1.7 } : null);
  assert.equal(run(8, [bounce]).length, 1);
});

test('a ball that rises past the rim first is marked when it comes down', () => {
  // Up past the rim at `up`, out of sight above it, and down to the rim `flight` seconds later.
  const over = (up: number, flight: number): Thing => (t) => {
    if (t < up - 0.5 || t > up + flight + 0.5) return null;
    const rise = RIM_ROW - (t - up) * 40;
    const fall = RIM_ROW + (t - up - flight) * 28;
    return { x: 11, y: t < up + flight / 2 ? rise : fall, r: 1.7 };
  };
  for (const flight of [1.1, 1.8]) {
    const found = run(16, [over(3, flight), over(10, flight)]);
    assert.equal(found.length, 2);
    [3, 10].forEach((up, i) => assert.ok(Math.abs(found[i] - 0.4 - (up + flight)) < 0.4, `${found[i]} for ${up + flight}`));
  }
});

test('people under the rim, balls that stay away, light and bumps are not shots', () => {
  const walk: Thing = (t) => ({ x: (t - 3) * 8, y: ROWS + 1, r: 8 });
  const wide: Thing = (t) => (t > 3 && t < 4 ? { x: 1, y: (t - 3) * 20, r: 1.7 } : null);
  assert.deepEqual(run(8, [walk]), []);
  assert.deepEqual(run(8, [wide]), []);
  assert.deepEqual(run(12, [], (t) => 30 * Math.sin(t / 4)), []);
  assert.deepEqual(run(8, [], (t) => (t > 3 ? 50 : 0)), []);
});

test('the area is square cells around the rim, also in upright video', () => {
  for (const aspect of [16 / 9, 9 / 16]) {
    const a = scanArea({ x: 0.5, y: 0.4, r: 0.03 }, aspect);
    assert.ok(Math.abs((a.w / COLS) * aspect - a.h / ROWS) < 1e-9);
    assert.ok(Math.abs(a.x + a.w / 2 - 0.5) < 1e-9);
    assert.ok(Math.abs(a.y + (a.h * (RIM_ROW + 0.5)) / ROWS - 0.4) < 1e-9);
  }
});

const at = (...times: number[]) => times.map((t) => ({ t }));

test('found shots join the marked ones without doubling them', () => {
  const marks = withFound([{ id: 4, t: 10, call: 'made' }], at(3, 10.6, 20));
  assert.deepEqual(marks, [{ id: 5, t: 3, call: null }, { id: 4, t: 10, call: 'made' }, { id: 6, t: 20, call: null }]);
});

test('searching again replaces what the last search found, but never a call', () => {
  const marks = withFound([{ id: 1, t: 5, call: null }, { id: 2, t: 9, call: 'missed' }, { id: 3, t: 14, call: null }], at(9.3, 20));
  assert.deepEqual(marks, [{ id: 2, t: 9, call: 'missed' }, { id: 4, t: 20, call: null }]);
  assert.deepEqual(withFound([{ id: 1, t: 5, call: null }], []), []);
});

test("a new search replaces the app's calls, and keeps what the player said", () => {
  const app = { id: 1, t: 10, call: 'made' as const, app: 'made' as const };
  const changed = { id: 2, t: 20, call: 'made' as const, app: 'missed' as const };
  const settled = { id: 3, t: 30, call: 'missed' as const, app: 'unsure' as const };
  const removed = [{ id: 4, t: 40, call: 'missed' as const, app: 'missed' as const }];
  assert.deepEqual(withFound([app, changed, settled], at(10, 20, 30, 40, 50), removed), [{ id: 5, t: 10, call: null }, changed, settled, { id: 6, t: 50, call: null }]);
});

test('a found shot remembers where the rim was', () => {
  const rim = { x: 0.4, y: 0.3, r: 0.02 };
  assert.deepEqual(withFound([], [{ t: 3, rim }, { t: 9 }]), [{ id: 1, t: 3, call: null, rim }, { id: 2, t: 9, call: null }]);
});

/** A wall with bright stripes that shake by `shake` of a cell, and shots at `shots`. */
function stripes(seconds: number, shake: number, shots: Thing[], moving: boolean): number[] {
  const scan = new RimScan();
  for (let f = 0; f < seconds * 30; f++) {
    const t = f / 30;
    const off = shake * Math.sin(t * 9);
    const g = Float32Array.from({ length: ROWS * COLS }, (_, i) => {
      const [c, r] = [i % COLS, Math.floor(i / COLS)];
      if (shots.some((s) => { const p = s(t); return p && Math.hypot(c - p.x, r - p.y) < p.r; })) return 250;
      return c % 4 === 0 ? 180 - 120 * Math.abs(off) : c % 4 === 1 ? 60 + 120 * Math.max(0, off) : 60;
    });
    scan.push(t, g, moving);
  }
  return scan.end();
}

test('edges that flicker as the camera moves are not a ball, and do not hide one', () => {
  assert.equal(stripes(12, 0.2, [shot(3), shot(8)], true).length, 2);
  assert.notEqual(stripes(12, 0.2, [shot(3), shot(8)], false).length, 2);
});

test('the rim leaving the picture ends the shot, and what comes back is not one', () => {
  const scan = new RimScan();
  const plain = (v: number) => new Float32Array(ROWS * COLS).fill(v);
  for (let f = 0; f < 60; f++) scan.push(f / 30, plain(100), true);
  // Back after three seconds, in another light and partly outside the picture.
  for (let f = 150; f < 240; f++) scan.push(f / 30, plain(170).fill(0, 0, f < 200 ? COLS * 8 : COLS * 2), true);
  assert.deepEqual(scan.end(), []);
});
