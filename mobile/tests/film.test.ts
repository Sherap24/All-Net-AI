import assert from 'node:assert/strict';
import { test } from 'node:test';
import { addMark, clipWindow, closeUp, fit, type Mark, isChanged, neighbour, nextWaiting, removeMark, setAppCall, tallyLine, toCall, whoCalled, newMeta, parseMeta, recordLimit, saveMeta, setCall, shotWindow, speedsFor, tally } from '../src/film/model.ts';

const NOW = '2026-12-22T20:00:00.000Z';

test('details survive a save, and damaged ones never lose the video', () => {
  const m = { ...newMeta(NOW, 'library'), width: 270, height: 480, durationS: 12.5, fps: 59.9, rim: { x: 0.7, y: 0.3, r: 0.04 }, rimAt: 2.5, searched: true, marks: [{ id: 1, t: 3, call: 'made' as const, rim: { x: 0.6, y: 0.35, r: 0.05 } }, { id: 2, t: 8, call: null }], kind: 'three' as const, note: 'tired, "left" hand', freed: true };
  assert.deepEqual(parseMeta(saveMeta(m), 'x'), m);
  // Only the details are saved, not what the store adds to them.
  assert.deepEqual(Object.keys(JSON.parse(saveMeta({ ...m, uri: 'file:///x', id: 'a' } as typeof m))).sort(), Object.keys(m).sort());
  for (const bad of [null, '', '{', '[]', '7', 'null']) assert.deepEqual(parseMeta(bad, NOW), newMeta(NOW, 'camera'));
  const odd = parseMeta(JSON.stringify({ createdAt: 'soon', width: -1, rim: { x: 9, y: 0.5, r: 5 }, marks: [{ id: 2, t: 9, call: 'made' }, { id: 1, t: 4, call: 'missed' }, { id: 1, t: 5, call: 'made' }, { id: 3, t: -1, call: 'made' }, { id: 4, t: 1, call: 'dunk' }, null], kind: 'dunks', note: 7, freed: 'yes' }), NOW);
  assert.deepEqual([odd.kind, odd.note, odd.freed], [null, '', false]);
  assert.equal(odd.createdAt, NOW);
  assert.equal(odd.width, null);
  assert.deepEqual(odd.rim, { x: 1, y: 0.5, r: 0.2 });
  assert.deepEqual(odd.marks.map((x) => x.id), [1, 2]);
});

test("the app's call stays on record when the player changes, removes or adds shots", () => {
  let marks: Mark[] = [1, 2, 3, 4].map((id) => ({ id, t: id * 10, call: null }));
  marks = setAppCall(marks, 1, 'missed', 11.2);
  marks = setAppCall(marks, 2, 'missed');
  marks = setAppCall(marks, 3, 'made', 20);
  marks = setAppCall(marks, 4, 'unsure');
  assert.deepEqual(marks.map((m) => m.call), ['missed', 'missed', 'made', null]);
  assert.deepEqual([marks[0].t, marks[2].t], [11.299999999999999, 30]);
  assert.equal(marks.some(toCall), false);
  assert.equal(whoCalled({ marks, removed: [] }), 'The app called 3 shots.');

  marks = setCall(marks, 1, 'made');
  marks = setCall(marks, 4, 'made'); // settling an unsure one is not a change
  assert.deepEqual(marks.map(isChanged), [true, false, false, false]);
  marks = addMark(marks, 50, 'made').marks;
  const film = removeMark({ marks, removed: [] }, 2);
  assert.equal(whoCalled(film), 'The app called 3 shots. You changed 1, removed 1 and added 1.');
  // Kept in the saved details.
  const saved = parseMeta(JSON.stringify({ ...newMeta(NOW, 'camera'), ...film }), NOW);
  assert.deepEqual({ marks: saved.marks, removed: saved.removed }, film);
  // Changing it back is no change. Shots the player marked alone say nothing about the app.
  assert.equal(isChanged(setCall(marks, 1, 'missed')[0]), false);
  assert.equal(whoCalled({ marks: [{ id: 1, t: 1, call: 'made' }], removed: [] }), null);
});

test('marking keeps time order, and a second tap changes the call instead of adding a shot', () => {
  let marks: Mark[] = [];
  marks = addMark(marks, 20, 'made').marks;
  marks = addMark(marks, 8, 'missed').marks;
  assert.deepEqual(marks.map((m) => [m.id, m.t]), [[2, 8], [1, 20]]);
  const again = addMark(marks, 20.6, 'missed');
  assert.equal(again.id, 1);
  assert.deepEqual(tally(again.marks), { made: 0, called: 2, waiting: 0, shots: 2 });
  assert.deepEqual(tally(setCall(again.marks, 2, 'made')), { made: 1, called: 2, waiting: 0, shots: 2 });
});

test('previous and next work from a shot and from any moment', () => {
  const marks: Mark[] = [{ id: 5, t: 4, call: 'made' }, { id: 2, t: 9, call: 'missed' }];
  assert.equal(neighbour(marks, { id: 5 }, 1)?.id, 2);
  assert.equal(neighbour(marks, { id: 5 }, -1), null);
  assert.equal(neighbour(marks, { t: 6 }, -1)?.id, 5);
  assert.equal(neighbour(marks, { t: 6 }, 1)?.id, 2);
  assert.equal(neighbour([], { t: 6 }, 1), null);
});

test('a replay stays inside the video', () => {
  assert.deepEqual(shotWindow(1, 60), { start: 0, end: 1.7 });
  assert.deepEqual(shotWindow(59.8, 60), { start: 56.8, end: 60 });
  // A saved clip runs a second longer, also inside the video.
  assert.deepEqual(clipWindow(10, 60), { start: 7, end: 11.7 });
  assert.deepEqual(clipWindow(59.8, 60), { start: 56.8, end: 60 });
});

test('an eighth is only offered when the camera caught enough frames', () => {
  assert.deepEqual(speedsFor(null).map((s) => s.rate), [1, 0.5, 0.25]);
  assert.deepEqual(speedsFor(60).map((s) => s.rate), [1, 0.5, 0.25]);
  assert.deepEqual(speedsFor(239.8).map((s) => s.rate), [1, 0.5, 0.25, 0.125]);
});

test('the close-up puts the rim on screen and leaves no gap the picture could fill', () => {
  for (const [picture, view] of [
    [{ w: 480, h: 270 }, { w: 390, h: 500 }],
    [{ w: 270, h: 480 }, { w: 390, h: 500 }],
    [{ w: 480, h: 270 }, { w: 500, h: 360 }],
  ]) {
    for (const rim of [{ x: 0.5, y: 0.5, r: 0.03 }, { x: 0.02, y: 0.02, r: 0.02 }, { x: 0.98, y: 0.4, r: 0.1 }]) {
      const z = closeUp(rim, picture, view);
      const c = fit(picture, view);
      assert.ok(z.scale >= 1.5 && z.scale <= 6);
      const x = view.w / 2 + z.x + (rim.x - 0.5) * c.w * z.scale;
      const y = view.h / 2 + z.y + (rim.y - 0.5) * c.h * z.scale;
      assert.ok(x >= 0 && x <= view.w && y >= 0 && y <= view.h, `rim off screen at ${x},${y}`);
      for (const [size, room, shift] of [[c.w * z.scale, view.w, z.x], [c.h * z.scale, view.h, z.y]]) {
        if (size >= room) assert.ok(Math.abs(shift) <= (size - room) / 2 + 1e-6);
        else assert.equal(shift, 0);
      }
    }
  }
  assert.deepEqual(closeUp({ x: 0.5, y: 0.5, r: 0.03 }, { w: 16, h: 9 }, { w: 0, h: 0 }), { scale: 1, x: 0, y: 0 });
});

test('recording leaves the phone some space, and does not start for less than a minute', () => {
  assert.equal(recordLimit(600_000_000), null);
  assert.equal(recordLimit(1_100_000_000)?.seconds, 240);
  assert.equal(recordLimit(64_000_000_000)?.seconds, 1200);
});

test('review goes forward, then back to any shot left without a call', () => {
  const m = (id: number, call: Mark['call']): Mark => ({ id, t: id * 10, call });
  assert.equal(nextWaiting([m(1, null), m(2, null), m(3, null)], 20)?.id, 3);
  assert.equal(nextWaiting([m(1, null), m(2, 'made')], 20)?.id, 1);
  assert.equal(nextWaiting([m(1, 'made')], 0), null);
});

test('shots without a call are never counted as misses', () => {
  const m = (id: number, call: Mark['call']): Mark => ({ id, t: id, call });
  assert.equal(tallyLine([]), 'No shots marked yet');
  assert.equal(tallyLine([m(1, null)]), '1 shot to call');
  assert.equal(tallyLine([m(1, 'made'), m(2, null), m(3, 'missed'), m(4, null)]), '1 of 2 went in, 2 to call');
});
