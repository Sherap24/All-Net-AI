import assert from 'node:assert/strict';
import { test } from 'node:test';
import { type Ball, judge, type Look } from '../src/film/judge.ts';
import { ABOVE, callShot, FIELDS, lookArea, lookWindow, SPAN, toLooks } from '../src/film/look.ts';

const FPS = 30;
/** Gravity in rim widths: a rim is 0.457 m across. */
const G = 21;
const ball = (x: number, y: number, score = 0.9): Ball => ({ x, y, d: 0.5, score });
type At = (t: number) => Ball | null;
const looks = (at: At, seconds = 1.6): Look[] =>
  Array.from({ length: Math.round(seconds * FPS) }, (_, i) => {
    const b = at(i / FPS);
    return { t: 10 + i / FPS, balls: b ? [b] : [] };
  });
/** Falls from 2 rim widths above, crossing x at the height of the rim. In a net it slows down below the rim. */
const fall = (x: number, side = 0, net = false): At => (t) => {
  const y = -2 + 2 * t + (G * t * t) / 2;
  const at = Math.sqrt(1 + G * 0.38 * 0.5) / 3; // about when it is at the rim
  if (net && y > 0.1) {
    const since = t - (Math.sqrt(4 + 2 * G * 2.1) - 2) / G;
    return since > 1 ? null : ball(x, 0.1 + 2.4 * since);
  }
  return y > 3.4 ? null : ball(x + side * (t - at), y);
};

test('through the middle is a make, with and without a net', () => {
  assert.equal(judge(looks(fall(0.05))).call, 'made');
  assert.equal(judge(looks(fall(-0.1, 0, true))).call, 'made');
});

test('past the outside of the rim is a miss', () => {
  for (const x of [0.8, -0.9, 1.6]) assert.equal(judge(looks(fall(x))).call, 'missed', String(x));
});

test('on the edge of the rim the player decides', () => {
  for (const x of [0.45, -0.45]) assert.deepEqual([judge(looks(fall(x))).call, judge(looks(fall(x))).why], [null, 'edge']);
});

test('off the rim and away to the side is a miss', () => {
  const v = judge(looks((t) => (t < 0.3 ? ball(-2 + 6 * t, -1.6 + 4 * t) : t < 0.9 ? ball(-0.2 - 5 * (t - 0.3), -0.4 - 0.5 * (t - 0.3)) : null)));
  assert.deepEqual([v.call, v.why], ['missed', 'bounced-off']);
});

test('the call follows the last way down, after any bounces', () => {
  const bounceThen = (x: number): At => (t) => (t < 0.3 ? ball(0.6, -1.9 + 5 * t) : t < 0.8 ? ball(0.6 + (x - 0.6) * ((t - 0.3) / 0.5), -0.4 - 5 * (t - 0.3) + 10 * (t - 0.3) ** 2) : fallFrom(x, t - 0.8));
  const fallFrom = (x: number, t: number) => ball(x, -0.4 + 3 * t + (G * t * t) / 2);
  assert.equal(judge(looks(bounceThen(0))).call, 'made');
  assert.equal(judge(looks(bounceThen(1))).call, 'missed');
});

test('no ball, a ball from below, or one lost at the rim is never called', () => {
  assert.equal(judge([]).call, null);
  assert.equal(judge(looks(() => null)).call, null);
  // Thrown up through the net and caught again under it.
  assert.equal(judge(looks((t) => ball(0, 0.6 + Math.abs(t - 0.8) * 2))).call, null);
  // Last seen above the rim, then well below it.
  const f = fall(0);
  assert.equal(judge(looks((t) => { const b = f(t); return b && b.y > -1 && b.y < 2.2 ? null : b; })).call, null);
});

test('a faint ball counts only on the way between two clear ones', () => {
  const f = fall(0);
  const faint = (x: number): At => (t) => { const b = f(t); return b && b.y > -0.5 && b.y < 1.5 ? ball(x, b.y, 0.08) : b; };
  assert.equal(judge(looks(faint(0))).call, 'made');
  assert.equal(judge(looks(faint(1.5))).call, null);
});

test('a part of the hoop that looks a little like a ball does not fill the gap at the rim', () => {
  // Last seen clearly above the rim, then well past its side. In between only the hoop is there, as in every other picture.
  const f = fall(0);
  const lost = looks((t) => { const b = f(t); return b && b.y > -0.4 ? (b.y < 0.7 ? null : { ...b, x: -0.65 }) : b; });
  const hoop = lost.map((l) => ({ ...l, balls: [...l.balls, ball(0.03, 0.07, 0.07)] }));
  assert.equal(judge(lost).call, null);
  assert.equal(judge(hoop).call, null);
});

test('one frame of something else does not change the call', () => {
  const l = looks(fall(0.9));
  l[3].balls = [ball(-2.5, 3, 0.95), ...l[3].balls];
  assert.notEqual(judge(l).call, 'made');
});

test('the area is a square around the rim in any video shape, and balls come back in rim widths', () => {
  for (const aspect of [16 / 9, 9 / 16]) {
    const a = lookArea({ x: 0.5, y: 0.4, r: 0.03 }, aspect);
    assert.ok(Math.abs(a.w * aspect - a.h) < 1e-9);
    // The middle of the rim is where y is 0.
    const at = [(0.5 - a.x) / a.w, (0.4 - a.y) / a.h];
    const [l] = toLooks([7], [0, at[0], at[1], 0.1, 0.2, 0.9]);
    assert.ok(Math.abs(l.balls[0].x) < 1e-9 && Math.abs(l.balls[0].y) < 1e-9);
    assert.ok(Math.abs(l.balls[0].d - 0.1 * SPAN) < 1e-9);
  }
  assert.equal(lookWindow(0.5).from, 0);
});

test('the second half of the moments is only looked at when the first does not settle it', async () => {
  const run = async (at: At) => {
    const list = looks(at);
    let asked = 0;
    const v = await callShot({
      times: list.map((l) => l.t),
      find: async (moments) => {
        asked += moments.length;
        return moments.flatMap((m) => list[m].balls.flatMap((b) => [m, b.x / SPAN + 0.5, (b.y + ABOVE) / SPAN, b.d / SPAN, b.d / SPAN, b.score]));
      },
    });
    return { call: v.call, share: asked / list.length };
  };
  assert.equal(FIELDS, 6);
  assert.deepEqual(await run(fall(0)), { call: 'made', share: 0.5 });
  assert.deepEqual(await run(fall(0.45)), { call: null, share: 1 });
});
