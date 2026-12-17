import * as ImagePicker from 'expo-image-picker';
import { Platform } from 'react-native';
import type { PickedVideo } from '../api/types';

function toPicked(a: ImagePicker.ImagePickerAsset): PickedVideo {
  const fromUri = a.uri.split('?')[0].split('/').pop() || '';
  const type = a.mimeType || 'video/mp4';
  const ext = type.includes('quicktime') ? 'mov' : (type.split('/')[1] || 'mp4');
  let name = a.fileName || (fromUri.includes('.') ? fromUri : '');
  if (!name) name = `session.${ext}`;
  return {
    uri: a.uri,
    name,
    type,
    file: null,
    size: a.fileSize ?? null,
    durationMs: a.duration ?? null, // native: milliseconds
  };
}

// ---------------------------------------------------------------------------
// Web: our own hidden <input type="file">. expo-image-picker's web picker sets
// `capture="camera"` (not a standard value), reports duration in seconds, never
// resolves when metadata can't be read (iOS HEVC) and rejects files whose MIME
// type the browser leaves empty. Phones open the camera for
// `accept="video/*" capture="environment"` and the gallery/files without capture.

const VIDEO_EXT = /\.(mp4|m4v|mov|qt|webm|3gp|mkv|avi)$/i;

function guessType(name: string): string {
  const ext = (name.split('.').pop() || '').toLowerCase();
  if (ext === 'mov' || ext === 'qt') return 'video/quicktime';
  if (ext === 'webm') return 'video/webm';
  if (ext === '3gp') return 'video/3gpp';
  return 'video/mp4';
}

/** Duration in ms, or null if the browser can't read it within 4 s. */
function readDurationMs(url: string): Promise<number | null> {
  return new Promise((resolve) => {
    const v = document.createElement('video');
    let done = false;
    const finish = (ms: number | null) => {
      if (done) return;
      done = true;
      v.removeAttribute('src');
      resolve(ms);
    };
    v.preload = 'metadata';
    v.muted = true;
    v.onloadedmetadata = () => finish(isFinite(v.duration) && v.duration > 0 ? Math.round(v.duration * 1000) : null);
    v.onerror = () => finish(null);
    setTimeout(() => finish(null), 4000);
    v.src = url;
  });
}

function pickOnWeb(capture: boolean): Promise<PickedVideo | null> {
  return new Promise((resolve, reject) => {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = 'video/*';
    if (capture) input.setAttribute('capture', 'environment');
    input.style.display = 'none';
    input.setAttribute('data-testid', capture ? 'file-input-camera' : 'file-input-library');
    document.body.appendChild(input);
    let settled = false;
    const cleanup = () => {
      if (input.parentNode) input.parentNode.removeChild(input);
    };
    input.addEventListener('change', async () => {
      if (settled) return;
      settled = true;
      const file = input.files && input.files[0];
      cleanup();
      if (!file) return resolve(null);
      const name = file.name || 'session.mp4';
      const type = file.type || (VIDEO_EXT.test(name) ? guessType(name) : '');
      if (!type.startsWith('video/')) {
        reject(new Error('That file is not a video. Choose an MP4, MOV or WebM file.'));
        return;
      }
      const uri = URL.createObjectURL(file);
      const durationMs = await readDurationMs(uri);
      resolve({ uri, name, type, file, size: file.size, durationMs });
    });
    // Fired by Chrome/Safari/Firefox when the dialog is dismissed.
    input.addEventListener('cancel', () => {
      if (settled) return;
      settled = true;
      cleanup();
      resolve(null);
    });
    // Must run synchronously inside the tap handler (iOS requires a user gesture).
    input.click();
  });
}

export async function pickFromLibrary(): Promise<PickedVideo | null> {
  if (Platform.OS === 'web') return pickOnWeb(false);
  const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
  if (!perm.granted) throw new Error('Allow photo library access in Settings to choose a video.');
  const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['videos'], allowsEditing: false, quality: 1 });
  if (r.canceled || !r.assets?.length) return null;
  return toPicked(r.assets[0]);
}

export async function recordVideo(): Promise<PickedVideo | null> {
  if (Platform.OS === 'web') return pickOnWeb(true);
  const perm = await ImagePicker.requestCameraPermissionsAsync();
  if (!perm.granted) throw new Error('Allow camera access in Settings to record a session.');
  const r = await ImagePicker.launchCameraAsync({
    mediaTypes: ['videos'],
    videoMaxDuration: 20 * 60,
    videoQuality: ImagePicker.UIImagePickerControllerQualityType.High,
  });
  if (r.canceled || !r.assets?.length) return null;
  return toPicked(r.assets[0]);
}
