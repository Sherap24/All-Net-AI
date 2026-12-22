import { requireOptionalNativeModule } from 'expo';

/** Small grey pictures of one area of a video, a batch at a time. */
export interface AreaReader {
  /** Null at the end. `cells` holds rows x cols values for each time. */
  next(): Promise<{ times: number[]; cells: Uint8Array } | null>;
  close(): void;
}
export interface Area {
  x: number;
  y: number;
  w: number;
  h: number;
}

interface Native {
  open(path: string, area: number[], cols: number, rows: number, fps: number): Promise<number>;
  next(id: number, count: number): Promise<{ times: number[]; cells: string }>;
  close(id: number): Promise<void>;
}
const native = requireOptionalNativeModule<Native>('RimScan');

/** Only the Android app can read videos this way so far. */
export const canRead = native !== null;

export async function openArea(uri: string, area: Area, cols: number, rows: number, fps: number): Promise<AreaReader> {
  if (!native) throw new Error('unsupported');
  const id = await native.open(decodeURIComponent(uri.replace(/^file:\/\//, '')), [area.x, area.y, area.w, area.h], cols, rows, fps);
  return {
    async next() {
      const { times, cells } = await native.next(id, 60);
      if (!times.length) return null;
      return { times, cells: Uint8Array.from(atob(cells), (c) => c.charCodeAt(0)) };
    },
    close: () => void native.close(id).catch(() => {}),
  };
}
