import assert from 'node:assert/strict';
import { test } from 'node:test';
// RimFollower.kt does the same on the phone.
import { RimFollower } from '../scripts/film-calls/follow-rim.mjs';

const W = 360;
const H = 640;
const RIM = { x: 291.6, y: 153.6, k: 25.2, a: 0 };

/** Brightness only: a wall, the thin rim in the middle of RIM, and whatever else is drawn on top. */
function picture(at: (x: number, y: number) => number | null, wall: (x: number, y: number) => number = () => 91) {
  const px = new Uint8Array(W * H);
  for (let y = 0; y < H; y++)
    for (let x = 0; x < W; x++) {
      const rim = Math.abs(y - 153) <= 1 && x >= 279 && x <= 304 ? 67 : null;
      px[y * W + x] = at(x, y) ?? rim ?? wall(x, y);
    }
  return px;
}
const ball = (cx: number, cy: number) => (x: number, y: number) => (Math.hypot(x - cx, y - cy) <= 6.55 ? 124 : null);
const none = () => null;
/** A backboard's outline on a wall that is not even. */
const board = (x: number, y: number) => {
  const [u, v] = [Math.abs(x - 291), Math.abs(y - 126)];
  return u <= 48 && v <= 32 && (u >= 46 || v >= 30) ? 215 : 70 + 12 * Math.sin(x / 9 + y / 23) + 12 * Math.sin(y / 11 - x / 31);
};

test('on a plain wall the rim stays put, wherever exactly it was marked', () => {
  const lost: string[] = [];
  for (const dy of [-1.8, -1.6, -1.4, -0.8, -0.4, -0.32, 0, 0.4])
    for (const dx of [-0.7, 0, 0.7]) {
      const rim = { ...RIM, x: RIM.x + dx, y: RIM.y + dy };
      const f = new RimFollower(picture(none), W, H, rim);
      // Nothing, the ball falling past, as in e2e/android/calls/shots.mp4, and nothing again.
      for (let i = 0; i < 45; i++) {
        const s = (i - 5) / 30;
        const at = f.next(i / 30, picture(s < 0 ? none : ball(RIM.x, RIM.y + (-4 + 2 * s + 10.5 * s * s) * RIM.k)));
        if (!at || at.x !== rim.x || at.y !== rim.y || at.moving) {
          lost.push(`${dx} ${dy} from picture ${i}`);
          break;
        }
      }
    }
  assert.deepEqual(lost, []);
});

test('a ball that was there when the rim was marked is not followed', () => {
  const f = new RimFollower(picture(ball(291, 120)), W, H, RIM);
  for (let i = 1; i < 12; i++) assert.deepEqual(f.next(i / 30, picture(ball(291, 120 + i * 6))), { ...RIM, moving: false });
  assert.deepEqual(f.next(1, picture(none)), { ...RIM, moving: false });
});

test('the rim is followed when the camera moves, also when a ball was there', () => {
  const f = new RimFollower(picture(ball(291, 120), board), W, H, RIM);
  const seen = picture(none, board);
  for (let i = 1; i <= 6; i++) {
    const moved = new Uint8Array(W * H);
    // The camera goes 2 to the right and 1 down each time.
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) moved[y * W + x] = seen[Math.min(H - 1, y + i) * W + Math.min(W - 1, x + 2 * i)];
    const at = f.next(i / 30, moved);
    assert.ok(at && at.moving && Math.hypot(at.x - (RIM.x - 2 * i), at.y - (RIM.y - i)) < 1, `picture ${i}`);
  }
});
