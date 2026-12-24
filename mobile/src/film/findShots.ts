import { openArea } from './reader';
import { COLS, RimScan, ROWS, SCAN_FPS, scanArea } from './scan';
import type { Film } from './store';

/** Goes through the whole video. `onProgress` gets how far it is and how many shots it has so far. */
export async function findShots(film: Film, onProgress: (at: number, found: number) => void, stopped: () => boolean): Promise<number[] | null> {
  if (!film.rim) return null;
  const reader = await openArea(film.uri, scanArea(film.rim, (film.width ?? 16) / (film.height ?? 9)), COLS, ROWS, SCAN_FPS);
  try {
    const scan = new RimScan();
    const n = COLS * ROWS;
    for (;;) {
      const b = await reader.next();
      if (stopped()) return null;
      if (!b) return scan.end();
      b.times.forEach((t, i) => scan.push(t, b.cells.subarray(i * n, (i + 1) * n)));
      onProgress(film.durationS ? Math.min(1, b.times[b.times.length - 1] / film.durationS) : 0, scan.found.length);
    }
  } finally {
    reader.close();
  }
}
