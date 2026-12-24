import assert from 'node:assert/strict';
import { test } from 'node:test';
import { goalFraction, litTicks, ringTicks } from '../src/components/score/ring.ts';
import { nextIndex } from '../src/components/review/queue.ts';
import { halves, judgedLine } from '../src/lib/recap.ts';

test('the ring lights one tick for the first shot and all of them only when closed', () => {
  assert.equal(litTicks(0, 50, 50), 0);
  assert.equal(litTicks(1, 100, 50), 1);
  assert.equal(litTicks(32, 50, 50), 32);
  assert.equal(litTicks(49, 50, 50), 49);
  assert.equal(litTicks(50, 50, 50), 50);
  assert.equal(litTicks(88, 50, 50), 50);
  const t = ringTicks(228, 50);
  assert.equal(t.length, 50);
  // The first tick points straight up from the centre.
  assert.match(t[0]!, /^M114\.00 18\.00L114\.00 4\.00$/);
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
