// What "Send my results" puts in its file. Pure, so it can be tested in Node: tests/results.test.ts.
import type { FilmMeta, Mark } from './model';

export interface Sender {
  /** Random, made on this phone. It tells two files from the same phone apart from two players. */
  install: string;
  app: string;
  system: string;
}

const round = (v: number, places: number) => Number(v.toFixed(places));
const shot = ({ id, t, call, app }: Mark) => ({ id, t: round(t, 2), call, ...(app ? { app } : {}) });

/**
 * Every session's date, shots and calls. Fields are named one by one, so the video, the pictures, their
 * places on the phone and anything added later stay out unless someone puts them here.
 */
export function resultsFile(films: Array<FilmMeta & { id: string }>, from: Sender, sentAt: string): string {
  const sessions = [...films]
    .sort((a, b) => a.createdAt.localeCompare(b.createdAt))
    .map((f) => ({
      id: f.id,
      createdAt: f.createdAt,
      source: f.source,
      durationS: f.durationS,
      fps: f.fps,
      width: f.width,
      height: f.height,
      rim: f.rim,
      searched: f.searched,
      shots: f.marks.map(shot),
      removed: f.removed.map(shot),
    }));
  return JSON.stringify({ format: 'airball-results', version: 1, sentAt, ...from, sessions });
}

export const resultsName = (sentAt: string): string => `airball-results-${sentAt.slice(0, 10)}.json`;
