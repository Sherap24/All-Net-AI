import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { computeStats, sessionStats, type Judgeable } from '../src/lib/stats.ts';
import { parseCalls, withCall, type SampleCalls } from '../src/sample/corrections.ts';

const sampleShots = JSON.parse(readFileSync(new URL('../src/sample/shots.json', import.meta.url), 'utf8')).shots as Array<{
  id: number;
  outcome: Judgeable['outcome'];
  film: string;
}>;
const IDS = sampleShots.map((s) => s.id);
const stats = (calls: SampleCalls) =>
  computeStats(sampleShots.map((s) => ({ outcome: s.outcome, correction: calls[s.id] ?? null })));
const brief = (calls: SampleCalls) => {
  const s = stats(calls);
  return [s.attempts, s.made, s.missed, s.pending, s.judged, s.make_pct == null ? null : Math.round(s.make_pct)];
};
const firstPending = sampleShots.find((s) => s.outcome === 'uncertain')!.id;

test('the sample starts at 32 attempts, 12 made, 8 missed, 12 pending, 60% on 20', () => {
  assert.deepEqual(brief({}), [32, 12, 8, 12, 20, 60]);
});

test('calling a pending shot made gives 13 of 21, 62%, 11 pending, still 32 attempts', () => {
  assert.deepEqual(brief(withCall({}, firstPending, 'made')), [32, 13, 8, 11, 21, 62]);
});

test('undo restores every value', () => {
  assert.deepEqual(stats(withCall(withCall({}, firstPending, 'made'), firstPending, null)), stats({}));
});

test('retrying the same call counts once', () => {
  const once = withCall({}, firstPending, 'made');
  assert.deepEqual(stats(withCall(once, firstPending, 'made')), stats(once));
});

test('a false attempt leaves the total, and "can\'t tell" leaves the queue but stays uncertain', () => {
  assert.deepEqual(brief(withCall({}, firstPending, 'not_a_shot')), [31, 12, 8, 11, 20, 60]);
  const s = stats(withCall({}, firstPending, 'cant_tell'));
  assert.deepEqual([s.attempts, s.uncertain, s.pending, s.missed], [32, 12, 11, 8]);
});

test('no judged shots gives no percentage, not zero', () => {
  const s = computeStats([{ outcome: 'uncertain', correction: null }]);
  assert.equal(s.make_pct, null);
  assert.equal(s.missed, 0);
});

test('saved calls survive a round trip and damaged data is ignored', () => {
  const calls = withCall(withCall({}, 4, 'made'), 6, 'missed');
  assert.deepEqual(parseCalls(JSON.stringify(calls), IDS), calls);
  assert.deepEqual(parseCalls('{broken', IDS), {});
  assert.deepEqual(parseCalls('[1,2]', IDS), {});
  assert.deepEqual(parseCalls('{"4":"swish","999":"made","6":"missed"}', IDS), { 6: 'missed' });
  assert.deepEqual(parseCalls(null, IDS), {});
});

// Product expectations from the planning notes: [raw outcome, correction] -> [attempts, judged, make %, pending].
const cases: Array<[string, Array<[Judgeable['outcome'], Judgeable['correction']]>, [number, number, number | null, number]]> = [
  ['nothing judged', [['uncertain', null]], [1, 0, null, 1]],
  ['false and unclear', [['made', null], ['missed', null], ['uncertain', 'not_a_shot'], ['uncertain', 'cant_tell']], [3, 2, 50, 0]],
  ['override', [['made', 'missed'], ['missed', null], ['uncertain', null]], [3, 2, 0, 1]],
  ['all removed', [['uncertain', 'not_a_shot']], [0, 0, null, 0]],
  ['manual make', [['uncertain', 'made'], ['uncertain', 'cant_tell']], [2, 1, 100, 0]],
];
for (const [name, shots, expected] of cases) {
  test(`correction contract: ${name}`, () => {
    const s = computeStats(shots.map(([outcome, correction]) => ({ outcome, correction })));
    assert.deepEqual([s.attempts, s.judged, s.make_pct, s.pending], expected);
  });
}

test('shots the player reported stay in the totals while reviewing', () => {
  const loaded: Judgeable[] = [{ outcome: 'made', correction: null }, { outcome: 'uncertain', correction: null }];
  const server = { ...computeStats(loaded), attempts: 3, made: 2, judged: 2 };
  const s = sessionStats([loaded[0], { outcome: 'uncertain', correction: 'missed' }], server, loaded);
  assert.deepEqual([s.attempts, s.made, s.missed, s.judged, s.pending], [3, 2, 1, 3, 0]);
});
