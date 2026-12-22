import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  boxFrom, cornerOf, CORNERS, finishBox, fitFrame, HANDLE_R, handleCenter, hitHandle, opposite, toDisplay, toFrame,
} from '../src/components/capture/box.ts';

const land = { w: 1280, h: 720 };
const port = { w: 1080, h: 1920 };

test('landscape and portrait frames keep their proportions and fit', () => {
  const a = fitFrame(land, 358, 460);
  assert.equal(a.w, 358);
  assert.ok(Math.abs(a.w / a.h - 1280 / 720) < 1e-9);
  const b = fitFrame(port, 358, 460);
  assert.equal(b.h, 460);
  assert.ok(Math.abs(b.w / b.h - 1080 / 1920) < 1e-9);
});

test('the same box survives a layout change', () => {
  const box = { x1: 790, y1: 240, x2: 910, y2: 285 };
  for (const [maxW, maxH] of [[358, 460], [780, 234], [688, 460]]) {
    const disp = fitFrame(land, maxW, maxH);
    const a = toFrame(toDisplay({ x: box.x1, y: box.y1 }, land, disp), land, disp);
    const b = toFrame(toDisplay({ x: box.x2, y: box.y2 }, land, disp), land, disp);
    assert.deepEqual(finishBox(boxFrom(a, b), land), box);
  }
});

test('display points map to portrait frame pixels and are clamped to the frame', () => {
  const disp = fitFrame(port, 358, 460);
  const mid = toFrame({ x: disp.w / 2, y: disp.h / 4 }, port, disp);
  assert.deepEqual([Math.round(mid.x), Math.round(mid.y)], [540, 480]);
  assert.deepEqual(toFrame({ x: -20, y: 9999 }, port, disp), { x: 0, y: 1920 });
  assert.deepEqual(toFrame({ x: 5, y: 5 }, port, { w: 0, h: 0 }), { x: 0, y: 0 });
});

test('drawing works in any direction; specks are refused', () => {
  assert.deepEqual(boxFrom({ x: 50, y: 60 }, { x: 10, y: 20 }), { x1: 10, y1: 20, x2: 50, y2: 60 });
  assert.equal(finishBox({ x1: 10, y1: 10, x2: 17, y2: 40 }, land), null);
  assert.deepEqual(finishBox({ x1: -5, y1: 700.4, x2: 40.6, y2: 900 }, land), { x1: 0, y1: 700, x2: 41, y2: 720 });
});

test('every handle can be grabbed, even on a rim a few dp tall', () => {
  const disp = fitFrame(land, 358, 460);
  const box = { x1: 790, y1: 240, x2: 910, y2: 285 };
  for (const c of CORNERS) {
    const h = handleCenter(box, c, land, disp);
    assert.equal(hitHandle(h, box, land, disp), c);
    // 48dp across, all of it on the canvas.
    assert.ok(h.x >= HANDLE_R && h.x <= disp.w - HANDLE_R && h.y >= HANDLE_R && h.y <= disp.h - HANDLE_R);
  }
  // Starting on the box itself draws a new one.
  assert.equal(hitHandle(toDisplay({ x: 850, y: 262 }, land, disp), box, land, disp), null);
  assert.equal(hitHandle(toDisplay(cornerOf(box, 'tl'), land, disp), box, land, disp), null);
  assert.equal(hitHandle({ x: 10, y: 10 }, null, land, disp), null);
});

test('handles stay on the canvas when the rim is at its edge', () => {
  const disp = fitFrame(land, 358, 460);
  const h = handleCenter({ x1: 0, y1: 0, x2: 60, y2: 20 }, 'tl', land, disp);
  assert.deepEqual(h, { x: HANDLE_R, y: HANDLE_R });
});

test('opposite corners', () => {
  for (const c of CORNERS) assert.equal(opposite(opposite(c)), c);
  assert.equal(opposite('tl'), 'br');
});
