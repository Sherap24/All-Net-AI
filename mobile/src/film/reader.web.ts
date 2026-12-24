import type { Rim } from './model';
import type { Area, AreaReader } from './reader';

export type { Area, AreaReader };
export const canRead = true;

/** Steps through the video in the browser. Slower than the phone app, used to test the same rules, and for a still camera only. */
export async function openArea(uri: string, area: Area, cols: number, rows: number, _fps: number, rim: Rim): Promise<AreaReader> {
  const v = document.createElement('video');
  v.muted = true;
  v.src = uri;
  await new Promise<void>((resolve, reject) => {
    v.onloadeddata = () => resolve();
    v.onerror = () => reject(new Error('unreadable'));
  });
  // Some browser recordings don't say how long they are, and stepping through one would never end.
  if (!Number.isFinite(v.duration)) throw new Error('no length');
  const c = document.createElement('canvas');
  c.width = cols * 4;
  c.height = rows * 4;
  const g = c.getContext('2d', { willReadFrequently: true })!;
  const step = 1 / 15;
  let t = 0;
  return {
    async next() {
      const times: number[] = [];
      const cells: number[] = [];
      for (let i = 0; i < 8 && t < v.duration; i++, t += step) {
        const seeked = new Promise<void>((resolve) => (v.onseeked = () => resolve()));
        v.currentTime = t;
        await seeked;
        g.clearRect(0, 0, c.width, c.height);
        g.drawImage(v, area.x * v.videoWidth, area.y * v.videoHeight, area.w * v.videoWidth, area.h * v.videoHeight, 0, 0, c.width, c.height);
        const d = g.getImageData(0, 0, c.width, c.height).data;
        for (let r = 0; r < rows; r++)
          for (let k = 0; k < cols; k++) {
            let sum = 0;
            for (let a = 0; a < 4; a++)
              for (let b = 0; b < 4; b++) {
                const p = ((r * 4 + a) * c.width + k * 4 + b) * 4;
                sum += 0.3 * d[p] + 0.59 * d[p + 1] + 0.11 * d[p + 2];
              }
            cells.push(sum / 16);
          }
        times.push(t);
      }
      return times.length ? { times, cells: Uint8Array.from(cells), rims: times.map(() => ({ ...rim, moving: false })) } : null;
    },
    close: () => v.removeAttribute('src'),
  };
}
