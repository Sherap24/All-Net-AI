import assert from 'node:assert/strict';
import { test } from 'node:test';
import { newMeta } from '../src/film/model.ts';
import { feedbackAnswer, resultsFile, resultsName } from '../src/film/results.ts';

const from = { install: 'abc123', app: '1.0.0', system: 'android 36' };
const NOW = '2026-12-24T20:00:00.000Z';

test('the results file has every session, oldest first, with the app\'s call and the player\'s', () => {
  const rim = { x: 0.5, y: 0.3, r: 0.04 };
  const newer = { ...newMeta('2026-12-23T10:00:00.000Z', 'camera'), id: 'b', rim, searched: true, marks: [{ id: 1, t: 3.14159, call: 'made' as const, app: 'missed' as const, rim }, { id: 2, t: 9, call: null }], removed: [{ id: 3, t: 12, call: 'made' as const, app: 'made' as const }] };
  const older = { ...newMeta('2026-12-20T10:00:00.000Z', 'library'), id: 'a' };
  const out = JSON.parse(resultsFile([newer, older], from, NOW, 'Nice app'));
  assert.deepEqual([out.format, out.version, out.sentAt, out.install, out.app, out.system], ['airball-results', 1, NOW, 'abc123', '1.0.0', 'android 36']);
  assert.equal(out.note, 'Nice app');
  assert.deepEqual(out.sessions.map((s: { id: string }) => s.id), ['a', 'b']);
  assert.deepEqual(out.sessions[1].shots, [{ id: 1, t: 3.14, call: 'made', app: 'missed' }, { id: 2, t: 9, call: null }]);
  assert.deepEqual(out.sessions[1].removed, [{ id: 3, t: 12, call: 'made', app: 'made' }]);
  assert.deepEqual(out.sessions[1].rim, rim);
});

test('no file names or places on the phone get into the results', () => {
  const film = { ...newMeta(NOW, 'camera'), id: 'a', uri: 'file:///data/films/a/video.mp4', thumb: 'file:///data/films/a/thumb.jpg', bytes: 5 };
  assert.doesNotMatch(resultsFile([film], from, NOW), /file:|video|thumb|bytes/);
});

test('the file is named after its day', () => assert.equal(resultsName(NOW), 'airball-results-2026-12-24.json'));

test('only a clear yes counts as sent', () => {
  assert.equal(feedbackAnswer('{"ok":true}'), null);
  assert.match(feedbackAnswer('{"ok":false,"code":"full"}')!, /tomorrow/);
  for (const bad of [null, '', 'null', '<html>Sign in</html>', '{"ok":"true"}', '{"ok":false}']) assert.match(feedbackAnswer(bad)!, /didn't send/);
});
