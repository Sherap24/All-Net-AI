import type { VideoPlayer } from 'expo-video';
import type { FilmMeta } from './model';
import { films } from './store';

/** The browser can't tell us the frame rate, and the picture comes from a canvas. */
export async function describe(id: string, player: VideoPlayer): Promise<Partial<FilmMeta>> {
  const film = await films.get(id);
  if (!film) return {};
  const v = document.createElement('video');
  v.muted = true;
  v.src = film.uri;
  await new Promise<void>((resolve, reject) => {
    v.onloadeddata = () => resolve();
    v.onerror = () => reject(new Error('unreadable'));
  });
  v.currentTime = Math.min(1, v.duration / 2);
  await new Promise<void>((resolve) => (v.onseeked = () => resolve()));
  const c = document.createElement('canvas');
  const k = Math.min(1, 480 / Math.max(v.videoWidth, v.videoHeight));
  c.width = Math.round(v.videoWidth * k);
  c.height = Math.round(v.videoHeight * k);
  try {
    c.getContext('2d')!.drawImage(v, 0, 0, c.width, c.height);
    await films.setThumb(id, c.toDataURL('image/jpeg', 0.8));
  } catch {
    // The list goes without a picture. The size matters more: the rim is placed by it.
  }
  return { width: v.videoWidth, height: v.videoHeight, durationS: Number.isFinite(v.duration) ? v.duration : player.duration || null };
}
