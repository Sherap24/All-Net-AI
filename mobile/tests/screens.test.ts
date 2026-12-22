import assert from 'node:assert/strict';
import { test } from 'node:test';
import { goalFraction, shotArc, splitQuad, toPath } from '../src/components/court/arc.ts';
import { nextIndex } from '../src/components/review/queue.ts';
import { halves, judgedLine } from '../src/lib/recap.ts';

test('the arc starts at the edge, passes the top and ends in the rim', () => {
  const q = shotArc(-12, { x: 215, y: 272 }, { x: 322, y: 338 });
  assert.deepEqual(q[2], { x: 322, y: 338 });
  const t = (215 + 12) / (322 + 12);
  const top = splitQuad(q, t)[0][2];
  assert.ok(Math.abs(top.x - 215) < 0.01 && Math.abs(top.y - 272) < 0.01);
  assert.match(toPath(q), /^M-12\.0 [\d.]+ Q/);
});

test('goal progress stays between 0 and 1', () => {
  assert.equal(goalFraction(0, 50), 0);
  assert.equal(goalFraction(32, 50), 0.64);
  assert.equal(goalFraction(80, 50), 1);
  assert.equal(goalFraction(10, 0), 0);
});

test('review moves forward, comes back for unskipped shots, then ends', () => {
  const ids = [4, 6, 9];
  const none = new Set<number>();
  assert.equal(nextIndex(ids, new Set([4]), none, 0), 1);
  assert.equal(nextIndex(ids, new Set([6]), none, 1), 2);
  assert.equal(nextIndex(ids, new Set([9]), none, 2), 0);
  assert.equal(nextIndex(ids, new Set([6, 9]), new Set([4]), 2), -1);
  assert.equal(nextIndex(ids, new Set(ids), none, 2), -1);
  assert.equal(nextIndex([4], new Set([4]), none, 0), -1);
});

test('halves ignore false attempts and need judged shots on both sides', () => {
  const s = (o: string) => ({ final_outcome: o as 'made' });
  assert.deepEqual(halves([s('made'), s('not_a_shot'), s('missed'), s('made'), s('uncertain')]), [
    { made: 1, judged: 2 },
    { made: 1, judged: 1 },
  ]);
  assert.equal(halves([s('made'), s('uncertain')]), null);
  assert.equal(halves([]), null);
});

test('the headline always names its denominator', () => {
  assert.equal(judgedLine(12, 20), '12 of 20 judged shots went in');
  assert.equal(judgedLine(0, 0), 'No shots judged yet.');
  assert.equal(judgedLine(0, 1), '0 of 1 judged shot went in');
});
