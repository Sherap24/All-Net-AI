import { ImageManipulator, SaveFormat } from 'expo-image-manipulator';
import type { VideoPlayer } from 'expo-video';
import type { FilmMeta } from './model';
import { films } from './store';

/**
 * Reads what the file itself says once the player has loaded it. The size comes from a real
 * picture, because the track's own numbers ignore that phones store upright video sideways.
 */
export async function describe(id: string, player: VideoPlayer): Promise<Partial<FilmMeta>> {
  const out: Partial<FilmMeta> = {};
  if (player.duration > 0) out.durationS = player.duration;
  const fps = player.videoTrack?.frameRate;
  if (fps && fps > 0) out.fps = fps;
  const [pic] = await player.generateThumbnailsAsync([Math.min(1, player.duration / 2)], { maxWidth: 480, maxHeight: 480 });
  if (pic) {
    out.width = pic.width;
    out.height = pic.height;
    try {
      const small = await ImageManipulator.manipulate(pic).renderAsync();
      const saved = await small.saveAsync({ format: SaveFormat.JPEG, compress: 0.8 });
      await films.setThumb(id, saved.uri);
    } catch {
      // The list goes without a picture. The size matters more: the rim is placed by it.
    }
  }
  return out;
}
