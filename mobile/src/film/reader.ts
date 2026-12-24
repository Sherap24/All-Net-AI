import { requireOptionalNativeModule } from 'expo';
import type { Rim } from './model';

/** Small grey pictures of the area around the rim, a batch at a time. The area moves with the rim. */
export interface AreaReader {
  /** Null at the end. `cells` holds rows x cols values for each time, and `rims` where the rim is, or null if it is out of view. */
  next(): Promise<{ times: number[]; cells: Uint8Array; rims: (SeenRim | null)[] } | null>;
  close(): void;
}
export interface SeenRim extends Rim {
  /** The camera moves, or did a moment ago. */
  moving: boolean;
}
export interface Area {
  x: number;
  y: number;
  w: number;
  h: number;
}

interface Native {
  open(path: string, area: number[], cols: number, rows: number, fps: number, rim: number[]): Promise<number>;
  next(id: number, count: number): Promise<{ times: number[]; cells: string; rims: number[] }>;
  close(id: number): Promise<void>;
}
const native = requireOptionalNativeModule<Native>('RimScan');

/** Only the Android app can read videos this way so far. */
export const canRead = native !== null;

export async function openArea(uri: string, area: Area, cols: number, rows: number, fps: number, rim: Rim, rimAt: number): Promise<AreaReader> {
  if (!native) throw new Error('unsupported');
  const id = await native.open(decodeURIComponent(uri.replace(/^file:\/\//, '')), [area.x, area.y, area.w, area.h], cols, rows, fps, [rim.x, rim.y, rim.r, rimAt]);
  return {
    async next() {
      const { times, cells, rims } = await native.next(id, 60);
      if (!times.length) return null;
      return {
        times,
        cells: Uint8Array.from(atob(cells), (c) => c.charCodeAt(0)),
        rims: times.map((_, i) => {
          const [x, y, r, , moving] = rims.slice(i * 5, i * 5 + 5);
          return r > 0 ? { x, y, r, moving: moving > 0 } : null;
        }),
      };
    },
    close: () => void native.close(id).catch(() => {}),
  };
}
