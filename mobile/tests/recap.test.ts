import assert from 'node:assert/strict';
import { test } from 'node:test';
import { bestRun } from '../src/lib/recap.ts';

test('the best run counts makes in a row, and shots without a call neither count nor break it', () => {
  assert.equal(bestRun([]), 0);
  assert.equal(bestRun(['missed', null]), 0);
  assert.equal(bestRun(['made', 'made', 'missed', 'made']), 2);
  assert.equal(bestRun(['made', null, 'made', 'made', 'missed', 'made']), 3);
});
