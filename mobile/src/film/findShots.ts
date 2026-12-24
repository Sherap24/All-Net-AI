import type { Rim } from './model';
import { openArea } from './reader';
import { COLS, type Found, RimScan, ROWS, SCAN_FPS, scanArea, seenAt } from './scan';
import type { Film } from './store';

/** Goes through the whole video. `onProgress` gets how far it is and how many shots it has so far. */
export async function findShots(film: Film, onProgress: (at: number, found: number) => void, stopped: () => boolean): Promise<Found[] | null> {
  const marked = film.rim;
  if (!marked) return null;
  const reader = await openArea(film.uri, scanArea(marked, (film.width ?? 16) / (film.height ?? 9)), COLS, ROWS, SCAN_FPS, marked, film.rimAt);
  try {
    const scan = new RimScan();
    const n = COLS * ROWS;
    /** Where the rim was in each picture that shows it. */
    const path: { t: number; rim: Rim }[] = [];
    const place = (t: number): Found => {
      const rim = path.findLast((p) => p.t <= seenAt(t) + 0.001)?.rim;
      return rim && !same(rim, marked) ? { t, rim: { x: rim.x, y: rim.y, r: rim.r } } : { t };
    };
    for (;;) {
      const b = await reader.next();
      if (stopped()) return null;
      if (!b) return scan.end().map(place);
      b.times.forEach((t, i) => {
        const rim = b.rims[i];
        if (!rim) return;
        path.push({ t, rim });
        scan.push(t, b.cells.subarray(i * n, (i + 1) * n), rim.moving);
      });
      onProgress(film.durationS ? Math.min(1, b.times[b.times.length - 1] / film.durationS) : 0, scan.found.length);
    }
  } finally {
    reader.close();
  }
}

/** Closer than anyone could tell. */
const same = (a: Rim, b: Rim) => Math.hypot(a.x - b.x, a.y - b.y) < 1e-6 && Math.abs(a.r - b.r) < 1e-6;
