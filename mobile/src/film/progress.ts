// The player's shooting over all their own videos, worked out on the phone. Pure: tests/progress.test.ts.
import { bestRun } from '../lib/recap.ts';
import { type FilmMeta, type Kind, KINDS, kindLabel, tally } from './model.ts';

export interface Progress {
  made: number;
  called: number;
  sessions: number;
  bestRun: number;
  mostMakes: number;
  /** Oldest first, one for each day with called shots, in the phone's own time zone. */
  days: Array<{ label: string; made: number; judged: number }>;
}

export function progress(films: FilmMeta[], kind: Kind | null = null): Progress {
  const list = films
    .filter((f) => (kind === null || f.kind === kind) && tally(f.marks).called > 0)
    .sort((a, b) => a.createdAt.localeCompare(b.createdAt));
  const out: Progress = { made: 0, called: 0, sessions: list.length, bestRun: 0, mostMakes: 0, days: [] };
  let last = '';
  for (const f of list) {
    const { made, called } = tally(f.marks);
    out.made += made;
    out.called += called;
    out.bestRun = Math.max(out.bestRun, bestRun(f.marks.map((m) => m.call)));
    out.mostMakes = Math.max(out.mostMakes, made);
    const date = new Date(f.createdAt);
    if (date.toDateString() !== last) {
      last = date.toDateString();
      out.days.push({ label: date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' }), made: 0, judged: 0 });
    }
    const day = out.days[out.days.length - 1];
    day.made += made;
    day.judged += called;
  }
  return out;
}

/** The shot types that have called shots, in the order they are offered. */
export const usedKinds = (films: FilmMeta[]) => KINDS.filter((k) => films.some((f) => f.kind === k.value && tally(f.marks).called > 0));

const cell = (v: string | number) => (/[",\r\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v));
const two = (n: number) => String(n).padStart(2, '0');

/** One row for each shot. Shots without a call have an empty result, so they are not mistaken for misses. */
export function shotsCsv(films: FilmMeta[]): string {
  const rows: Array<Array<string | number>> = [['Date', 'Time', 'Shot type', 'Note', 'Shot', 'Seconds into video', 'Result']];
  for (const f of [...films].sort((a, b) => a.createdAt.localeCompare(b.createdAt))) {
    const d = new Date(f.createdAt);
    f.marks.forEach((m, i) =>
      rows.push([
        `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`,
        `${two(d.getHours())}:${two(d.getMinutes())}`,
        kindLabel(f.kind) ?? '',
        f.note,
        i + 1,
        m.t.toFixed(1),
        m.call === 'made' ? 'Make' : m.call === 'missed' ? 'Miss' : '',
      ]),
    );
  }
  // The mark at the start tells Excel the letters are UTF-8.
  return `\uFEFF${rows.map((r) => r.map(cell).join(',')).join('\r\n')}\r\n`;
}
