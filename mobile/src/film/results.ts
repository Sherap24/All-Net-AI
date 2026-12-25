// What "Send feedback" sends: the player's words and their results. Pure, so it can be tested in Node: tests/results.test.ts.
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
export function resultsFile(films: Array<FilmMeta & { id: string }>, from: Sender, sentAt: string, note = ''): string {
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
  return JSON.stringify({ format: 'airball-results', version: 1, sentAt, ...from, note, sessions });
}

export const resultsName = (sentAt: string): string => `airball-results-${sentAt.slice(0, 10)}.json`;

/** Longest note the box takes. */
export const MAX_NOTE = 2000;

/** What to tell the player about the answer to a sent feedback, or null when it arrived. Null in means no usable answer. */
export function feedbackAnswer(text: string | null): string | null {
  let a: { ok?: unknown; code?: unknown } | null = null;
  try {
    a = JSON.parse(text ?? '');
  } catch {
    // A web page instead of an answer.
  }
  if (a?.ok === true) return null;
  return a?.code === 'full' ? 'We have had a lot of feedback today. Please send it again tomorrow. Your words are saved.' : "That didn't send. Please try again later. Your words are saved.";
}
