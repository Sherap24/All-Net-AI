// Pure geometry for the rim box. Tested in tests/hoop-box.test.ts.
// "Frame" coordinates are full-resolution video pixels, "display" coordinates are dp on the canvas.
import type { HoopBox } from '../../api/types';

export interface Size {
  w: number;
  h: number;
}
export interface Point {
  x: number;
  y: number;
}
export type Corner = 'tl' | 'tr' | 'bl' | 'br';
export const CORNERS: Corner[] = ['tl', 'tr', 'bl', 'br'];

/** The server rejects anything smaller. */
export const MIN_BOX_PX = 8;
/** Touch radius of a corner handle: a 48dp circle. */
export const HANDLE_R = 24;
/** Handles sit this far outside their corner, diagonally, so a small rim box stays visible under a thumb. */
const HANDLE_OFFSET = 24;

const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));

/** Largest size with the frame's proportions that fits; the same for portrait and landscape frames. */
export function fitFrame(frame: Size, maxW: number, maxH: number): Size {
  const aspect = frame.w > 0 && frame.h > 0 ? frame.w / frame.h : 16 / 9;
  const w = Math.max(0, Math.min(maxW, maxH * aspect));
  return { w, h: w / aspect };
}

export function toFrame(p: Point, frame: Size, disp: Size): Point {
  if (!(disp.w > 0 && disp.h > 0)) return { x: 0, y: 0 };
  return { x: clamp((p.x / disp.w) * frame.w, 0, frame.w), y: clamp((p.y / disp.h) * frame.h, 0, frame.h) };
}
export function toDisplay(p: Point, frame: Size, disp: Size): Point {
  if (!(frame.w > 0 && frame.h > 0)) return { x: 0, y: 0 };
  return { x: (p.x / frame.w) * disp.w, y: (p.y / frame.h) * disp.h };
}

/** Box from any two opposite corners, in either order. */
export function boxFrom(a: Point, b: Point): HoopBox {
  return { x1: Math.min(a.x, b.x), y1: Math.min(a.y, b.y), x2: Math.max(a.x, b.x), y2: Math.max(a.y, b.y) };
}

export function cornerOf(box: HoopBox, c: Corner): Point {
  return { x: c === 'tl' || c === 'bl' ? box.x1 : box.x2, y: c === 'tl' || c === 'tr' ? box.y1 : box.y2 };
}
export function opposite(c: Corner): Corner {
  return ({ tl: 'br', tr: 'bl', bl: 'tr', br: 'tl' } as const)[c];
}

/** Whole pixels inside the frame, or null if the box is too small to be a rim. */
export function finishBox(box: HoopBox, frame: Size): HoopBox | null {
  const r = {
    x1: Math.round(clamp(box.x1, 0, frame.w)),
    y1: Math.round(clamp(box.y1, 0, frame.h)),
    x2: Math.round(clamp(box.x2, 0, frame.w)),
    y2: Math.round(clamp(box.y2, 0, frame.h)),
  };
  return r.x2 - r.x1 >= MIN_BOX_PX && r.y2 - r.y1 >= MIN_BOX_PX ? r : null;
}

/** Centre of a corner's handle on the canvas, kept fully inside it. */
export function handleCenter(box: HoopBox, c: Corner, frame: Size, disp: Size): Point {
  const p = toDisplay(cornerOf(box, c), frame, disp);
  const dx = c === 'tl' || c === 'bl' ? -HANDLE_OFFSET : HANDLE_OFFSET;
  const dy = c === 'tl' || c === 'tr' ? -HANDLE_OFFSET : HANDLE_OFFSET;
  return {
    x: clamp(p.x + dx, HANDLE_R, Math.max(HANDLE_R, disp.w - HANDLE_R)),
    y: clamp(p.y + dy, HANDLE_R, Math.max(HANDLE_R, disp.h - HANDLE_R)),
  };
}

/** The handle under a touch, nearest first, or null (the touch draws a new box). */
export function hitHandle(p: Point, box: HoopBox | null, frame: Size, disp: Size): Corner | null {
  if (!box) return null;
  let best: Corner | null = null;
  let bestD = HANDLE_R;
  for (const c of CORNERS) {
    const h = handleCenter(box, c, frame, disp);
    const d = Math.hypot(p.x - h.x, p.y - h.y);
    if (d < bestD) {
      best = c;
      bestD = d;
    }
  }
  return best;
}
