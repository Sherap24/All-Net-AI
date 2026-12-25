import { requireOptionalNativeModule } from 'expo';
import { clipWindow, type Mark } from './model';
import type { Film } from './store';

interface Native {
  canSaveClips?(): boolean;
  saveClip(path: string, from: number, to: number, slower: number, name: string): Promise<void>;
}
const native = requireOptionalNativeModule<Native>('RimScan');

/** Android 10 and newer, where an app can add to the gallery without asking to read it. */
export const canSaveClips: boolean = (() => {
  try {
    return native?.canSaveClips?.() ?? false;
  } catch {
    return false;
  }
})();

/** Copies one shot out of the video into the phone's gallery, without sound. `rate` 0.25 makes it four times as long. */
export async function saveClip(film: Film, shot: Mark, rate: number): Promise<void> {
  if (!native) throw new Error('unsupported');
  const { start, end } = clipWindow(shot.t, film.durationS ?? 0);
  const d = new Date(film.createdAt);
  const day = [d.getFullYear(), d.getMonth() + 1, d.getDate()].map((v) => String(v).padStart(2, '0')).join('-');
  const n = film.marks.findIndex((m) => m.id === shot.id) + 1;
  await native.saveClip(decodeURIComponent(film.uri.replace(/^file:\/\//, '')), start, end, 1 / rate, `Airball ${day} shot ${n}.mp4`);
}
