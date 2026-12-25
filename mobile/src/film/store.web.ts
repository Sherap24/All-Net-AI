import type { PickedVideo } from '../api/types';
import { type FilmMeta, newMeta } from './model';
import type { Film } from './store';

// In a browser the videos last until the page is closed. The phone app is where they are kept.
const kept = new Map<string, Film>();
let n = 0;

export const films = {
  list: async (): Promise<Film[]> => [...kept.values()].reverse(),
  get: async (id: string): Promise<Film | null> => kept.get(id) ?? null,
  async update(id: string, change: Partial<FilmMeta>): Promise<Film> {
    const f = kept.get(id);
    if (!f) throw new Error('This video is no longer open. Choose it again.');
    const next = { ...f, ...change };
    kept.set(id, next);
    return next;
  },
  async setThumb(id: string, uri: string): Promise<void> {
    const f = kept.get(id);
    if (f) kept.set(id, { ...f, thumb: uri });
  },
  async dropVideo(id: string): Promise<void> {
    const f = kept.get(id);
    if (!f || f.freed) return;
    URL.revokeObjectURL(f.uri);
    kept.set(id, { ...f, freed: true, uri: '', bytes: 0 });
  },
  async remove(id: string): Promise<void> {
    const f = kept.get(id);
    if (f) URL.revokeObjectURL(f.uri);
    kept.delete(id);
  },
  async add(v: PickedVideo): Promise<string> {
    const id = `web${++n}`;
    kept.set(id, {
      ...newMeta(new Date().toISOString(), 'library'),
      durationS: v.durationMs ? v.durationMs / 1000 : null,
      id,
      uri: v.uri,
      thumb: null,
      bytes: v.size ?? 0,
    });
    return id;
  },
  begin: (): { id: string; path: string } => {
    throw new Error('Recording works in the phone app.');
  },
  finish: (_id: string): boolean => false,
  freeBytes: (): number => Number.POSITIVE_INFINITY,
};
