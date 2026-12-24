import assert from 'node:assert/strict';
import { test } from 'node:test';
import { dayKey, lastDays } from '../src/lib/activity.ts';

test('the last 14 days end today and cross a month end without gaps', () => {
  const days = lastDays(new Date(2026, 2, 5, 23, 30), 14).map(dayKey);
  assert.equal(days.length, 14);
  assert.equal(new Set(days).size, 14);
  assert.equal(days[0], '2026-02-20');
  assert.equal(days[13], '2026-03-05');
});

test('the clock change does not repeat or skip a day', () => {
  const days = lastDays(new Date(2026, 10, 3, 0, 15), 5).map(dayKey);
  assert.deepEqual(days, ['2026-10-30', '2026-10-31', '2026-11-01', '2026-11-02', '2026-11-03']);
});
