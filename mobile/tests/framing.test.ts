import assert from 'node:assert/strict';
import { test } from 'node:test';
import { frameClip } from '../src/components/review/framing.ts';

const RIM = { x: 0.806, y: 0.242 };
const boxes = [[350, 354], [320, 269], [400, 358], [820, 768], [432, 768], [900, 500], [300, 700]].map(([w, h]) => ({ w, h }));

test('the rim and the backboard above it are in view in any frame', () => {
  for (const box of boxes) {
    const f = frameClip(box, RIM, false);
    for (const y of [0.115, RIM.y, 0.29]) {
      const at = f.y + y * f.h;
      assert.ok(at >= 0 && at <= box.h, `${y} at ${at} in ${box.w}x${box.h}`);
    }
  }
});

test('the close-up has the rim well inside the frame', () => {
  for (const box of boxes) {
    const f = frameClip(box, RIM, true);
    const x = (f.x + RIM.x * f.w * f.zoom) / box.w;
    const y = (f.y + RIM.y * f.h * f.zoom) / box.h;
    assert.ok(x > 0.3 && x < 0.7 && y > 0.3 && y < 0.6, `${x}, ${y} in ${box.w}x${box.h}`);
  }
});

test('the clip always covers the frame', () => {
  for (const box of boxes) for (const close of [false, true]) {
    const f = frameClip(box, RIM, close);
    assert.ok(f.x <= 0 && f.y <= 0 && f.x + f.w * f.zoom >= box.w - 0.01 && f.y + f.h * f.zoom >= box.h - 0.01);
  }
});
