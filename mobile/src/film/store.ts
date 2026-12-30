import { Directory, File, Paths } from 'expo-file-system';
import type { PickedVideo } from '../api/types';
import { discardCopy } from '../lib/discardCopy';
import { type FilmMeta, newMeta, parseMeta, saveMeta } from './model';

/**
 * The player's own videos. Each has a folder in the app's private storage with the video, a
 * picture and its details. Removing the app removes them. Only the details, never the video or
 * the picture, leave the phone, and only when the player sends them (lib/feedback.ts).
 */
export interface Film extends FilmMeta {
  id: string;
  uri: string;
  thumb: string | null;
  bytes: number;
}

const root = () => new Directory(Paths.document, 'films');
const folder = (id: string) => new Directory(root(), id);
const VIDEO = /^video\.\w+$/;
/** Being written by the camera right now: not ready to list. */
const recording = new Set<string>();

function ensure(id: string): Directory {
  const d = folder(id);
  if (!d.exists) d.create({ intermediates: true, idempotent: true });
  return d;
}

const newId = () => `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
const fileName = (uri: string) => decodeURIComponent(uri.replace(/\/$/, '').split('/').pop() ?? '');

function read(id: string): Film | null {
  // The id can come from a link.
  if (!/^[a-z0-9]+$/.test(id) || recording.has(id)) return null;
  const dir = folder(id);
  if (!dir.exists) return null;
  const files = dir.list().filter((f): f is File => f instanceof File);
  const video = files.find((f) => VIDEO.test(fileName(f.uri)));
  const details = files.find((f) => fileName(f.uri) === 'film.json');
  const thumb = files.find((f) => fileName(f.uri) === 'thumb.jpg');
  if (!video || !video.size) {
    const m = details ? parseMeta(details.textSync(), new Date().toISOString()) : null;
    return m?.freed ? { ...m, id, uri: '', thumb: thumb?.uri ?? null, bytes: 0 } : null;
  }
  // If the app was closed before it saved the details, the video still shows up.
  const date = new Date(video.modificationTime ?? Date.now()).toISOString();
  return { ...parseMeta(details ? details.textSync() : null, date), freed: false, id, uri: video.uri, thumb: thumb?.uri ?? null, bytes: video.size };
}

function write(id: string, m: FilmMeta) {
  // Written beside the old file and then swapped, so closing the app halfway cannot leave half a file.
  const next = new File(folder(id), 'film.json.new');
  next.writeSync(saveMeta(m));
  next.moveSync(new File(folder(id), 'film.json'), { overwrite: true });
}

export const films = {
  async list(): Promise<Film[]> {
    if (!root().exists) return [];
    return root()
      .list()
      .filter((d): d is Directory => d instanceof Directory)
      .map((d) => {
        try {
          return read(fileName(d.uri));
        } catch {
          return null; // One unreadable video must not hide the others.
        }
      })
      .filter((f): f is Film => f !== null)
      .sort((a, b) => b.createdAt.localeCompare(a.createdAt));
  },
  async get(id: string): Promise<Film | null> {
    return read(id);
  },
  async update(id: string, change: Partial<FilmMeta>): Promise<Film> {
    const f = read(id);
    if (!f) throw new Error('This video is no longer on this phone.');
    write(id, { ...f, ...change });
    return { ...f, ...change };
  },
  /** Keeps a small picture for the list. */
  async setThumb(id: string, uri: string): Promise<void> {
    await new File(uri).move(new File(folder(id), 'thumb.jpg'), { overwrite: true });
  },
  /** Deletes only the video. The results are marked first, so closing the app halfway loses neither. */
  async dropVideo(id: string): Promise<void> {
    const f = read(id);
    if (!f || f.freed) return;
    write(id, { ...f, freed: true });
    new File(f.uri).delete();
  },
  async remove(id: string): Promise<void> {
    const d = folder(id);
    if (d.exists) d.delete();
  },
  /** Takes over a video from the picker, which left a copy in temporary storage. */
  async add(v: PickedVideo): Promise<string> {
    const id = newId();
    const dir = ensure(id);
    const ext = /\.(\w{2,4})$/.exec(v.name)?.[1].toLowerCase() ?? 'mp4';
    try {
      await new File(v.uri).move(new File(dir, `video.${ext}`));
      write(id, { ...newMeta(new Date().toISOString(), 'library'), durationS: v.durationMs ? v.durationMs / 1000 : null });
    } catch (e) {
      dir.delete();
      discardCopy(v.uri);
      throw e;
    }
    return id;
  },
  /** A place for the camera to write to. End it with `finish`. */
  begin(): { id: string; path: string } {
    const id = newId();
    const dir = ensure(id);
    recording.add(id);
    return { id, path: decodeURIComponent(new File(dir, 'video.mp4').uri.replace(/^file:\/\//, '')) };
  },
  /** Keeps what the camera wrote. False if it wrote nothing; the empty folder is removed. */
  finish(id: string): boolean {
    recording.delete(id);
    if (!read(id)) {
      const d = folder(id);
      if (d.exists) d.delete();
      return false;
    }
    try {
      write(id, newMeta(new Date().toISOString(), 'camera'));
    } catch {
      // No room for the details. The video is there, and `read` does without them.
    }
    return true;
  },
  freeBytes: (): number => Paths.availableDiskSpace,
};
