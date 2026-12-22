import assert from 'node:assert/strict';
import { test } from 'node:test';
import { nextDelay } from '../src/components/capture/backoff.ts';
import { fmtSize, isLarge, uploadProblem } from '../src/components/capture/uploadRules.ts';

const MB = 1024 * 1024;
const allow = { ok: true, limits: { max_upload_mb: 500, max_video_s: 600, storage_mb: 2048 }, used: { storage_mb: 1900 } } as const;

test('a video the server would refuse is stopped before it is sent', () => {
  assert.equal(uploadProblem({ size: 100 * MB, durationMs: 600_000 }, allow), null);
  assert.match(uploadProblem({ size: 501 * MB }, allow)!, /501 MB.*500 MB/);
  assert.match(uploadProblem({ size: 10 * MB, durationMs: 700_000 }, allow)!, /11\.7 minutes.*10 minutes/);
  assert.match(uploadProblem({ size: 200 * MB }, allow)!, /storage/);
});

test('the server tolerance on length is respected', () => {
  assert.equal(uploadProblem({ durationMs: 606_000 }, allow), null);
  assert.ok(uploadProblem({ durationMs: 607_000 }, allow));
});

test('unknown sizes and servers without limits are let through', () => {
  assert.equal(uploadProblem({}, allow), null);
  assert.equal(uploadProblem({ size: 9000 * MB }, { ok: true }), null);
  assert.equal(uploadProblem({ size: 9000 * MB }, null), null);
});

test('sizes', () => {
  assert.equal(fmtSize(256 * 1024), '0.3 MB');
  assert.equal(fmtSize(340 * MB), '340 MB');
  assert.equal(fmtSize(1.2 * 1024 * MB), '1.2 GB');
  assert.equal(fmtSize(null), '');
  assert.ok(isLarge(200 * MB) && !isLarge(199 * MB) && !isLarge(null));
});

test('retries slow down and stop growing', () => {
  assert.deepEqual([0, 1, 2, 3, 4, 50].map((n) => nextDelay(3000, n)), [3000, 6000, 12000, 24000, 30000, 30000]);
});
