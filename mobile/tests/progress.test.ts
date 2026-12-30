import assert from 'node:assert/strict';
import { test } from 'node:test';
import { type Call, type FilmMeta, newMeta } from '../src/film/model.ts';
import { progress, shotsCsv, usedKinds } from '../src/film/progress.ts';

const film = (at: Date, calls: Array<Call | null>, more: Partial<FilmMeta> = {}): FilmMeta => ({
  ...newMeta(at.toISOString(), 'camera'),
  marks: calls.map((call, i) => ({ id: i + 1, t: (i + 1) * 10, call })),
  ...more,
});
const X = 'made';
const o = 'missed';
// Newest first, as the store lists them. Local times, so the days are the same in every time zone.
const list = [
  film(new Date(2026, 11, 24, 18), [X, X, X, null], { kind: 'free', freed: true }),
  film(new Date(2026, 11, 22, 19), [o, X], { kind: 'three' }),
  film(new Date(2026, 11, 22, 9), [X, o, null], { kind: 'free' }),
  film(new Date(2026, 11, 21, 9), [null, null], { kind: 'mid' }),
];

test('progress adds up every session, oldest day first, and leaves out shots without a call', () => {
  const p = progress(list);
  assert.deepEqual([p.made, p.called, p.sessions, p.bestRun, p.mostMakes], [5, 7, 3, 3, 3]);
  assert.deepEqual(p.days.map((d) => [d.made, d.judged]), [[2, 4], [3, 3]]);
  assert.deepEqual(progress([]), { made: 0, called: 0, sessions: 0, bestRun: 0, mostMakes: 0, days: [] });
});

test('one shot type at a time, and only the ones with called shots are offered', () => {
  const p = progress(list, 'free');
  assert.deepEqual([p.made, p.called, p.sessions], [4, 5, 2]);
  assert.deepEqual(usedKinds(list).map((k) => k.value), ['free', 'three']);
});

test('the spreadsheet has a row for each shot, and awkward notes stay in one cell', () => {
  const at = new Date(2026, 0, 5, 7, 3);
  const lines = shotsCsv([film(at, [X, null], { kind: 'three', note: 'left, "tired"' })]).split('\r\n');
  assert.equal(lines[1], '2026-01-05,07:03,Threes,"left, ""tired""",1,10.0,Make');
  assert.equal(lines[2], '2026-01-05,07:03,Threes,"left, ""tired""",2,20.0,');
  assert.equal(lines.length, 4);
});
