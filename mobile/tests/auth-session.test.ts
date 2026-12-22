import assert from 'node:assert/strict';
import { test } from 'node:test';
import { encodeToken, encodeUser, parseToken, parseUser } from '../src/auth/session.ts';

const A = 'https://a.example.com';
const user = {
  id: 'u1', email: 'a@example.com', display_name: 'Ana', created_at: '2026-01-01', consent_training: false,
  plan: 'pro', plan_source: 'beta', trial_ends_at: null, entitlements: { trends: true },
} as const;

test('a token remembers the server that issued it', () => {
  assert.deepEqual(parseToken(encodeToken({ token: 't1', origin: A }), null), { token: 't1', origin: A });
  assert.deepEqual(parseToken(encodeToken({ token: 't1', origin: '' }), A), { token: 't1', origin: '' });
});

test('tokens from earlier versions belong to the build server, or to nobody', () => {
  assert.deepEqual(parseToken('eyJ.old', ''), { token: 'eyJ.old', origin: '' });
  assert.equal(parseToken('eyJ.old', null), null);
  assert.equal(parseToken(null, A), null);
  assert.equal(parseToken('{"token":5}', A), null);
  assert.equal(parseToken('{broken', A), null);
});

test('the saved profile round-trips without extra fields and only for its server', () => {
  const raw = encodeUser({ ...user, token: 'secret' } as never, A);
  assert.ok(!raw.includes('secret'));
  assert.deepEqual(parseUser(raw, A), user);
  assert.equal(parseUser(raw, 'https://b.example.com'), null);
  assert.equal(parseUser('nonsense', A), null);
  assert.equal(parseUser(null, A), null);
});
