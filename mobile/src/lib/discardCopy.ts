import { File, Paths } from 'expo-file-system';

/**
 * Deletes a video the picker or the system camera left in temporary storage. They can be gigabytes, and nobody can
 * reach them once the app lets go of them. Anything outside temporary storage is left alone.
 */
export function discardCopy(uri: string): void {
  try {
    if (!uri.startsWith(Paths.cache.uri)) return;
    const f = new File(uri);
    if (f.exists) f.delete();
  } catch {
    // The system clears temporary storage when it needs the room.
  }
}
