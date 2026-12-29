// Where a clip sits in its frame. No React Native imports: tested with node:test in tests/framing.test.ts.

export const ZOOM = 2.4;
/** Room kept above the rim, as a fraction of the clip's height, for the backboard and the ball coming down. */
const ABOVE_RIM = 0.14;

type Size = { w: number; h: number };
type Point = { x: number; y: number };

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/**
 * A 9:16 clip that fills `box`, as its size before zooming and the place of its top left corner. When the box is too
 * short for the whole clip, the cut comes off the bottom, so the rim stays in view. `close` centres the rim instead.
 */
export function frameClip(box: Size, rim: Point | null, close: boolean): { w: number; h: number; x: number; y: number; zoom: number } {
  const w = Math.max(box.w, (box.h * 9) / 16);
  const h = (w * 16) / 9;
  const zoom = close && rim ? ZOOM : 1;
  const W = w * zoom;
  const H = h * zoom;
  const x = close && rim ? box.w / 2 - rim.x * W : (box.w - W) / 2;
  const y = close && rim ? box.h * 0.42 - rim.y * H : rim ? -(rim.y - ABOVE_RIM) * H : (box.h - H) / 2;
  return { w, h, x: clamp(x, box.w - W, 0), y: clamp(y, box.h - H, 0), zoom };
}
