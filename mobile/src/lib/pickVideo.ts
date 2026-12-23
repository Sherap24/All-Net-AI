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

/** A capture problem with something the player can do about it. */
export class CaptureError extends Error {
  /** Permission is off for good: only the system settings can turn it back on. */
  openSettings: boolean;
  constructor(message: string, openSettings = false) {
    super(message);
    this.name = 'CaptureError';
    this.openSettings = openSettings;
  }
}

/** Runs a native picker and turns its errors into something readable. */
async function launch(open: () => Promise<ImagePicker.ImagePickerResult>): Promise<PickedVideo | null> {
  let r: ImagePicker.ImagePickerResult;
  try {
    r = await open();
  } catch (e) {
    const code = String((e as { code?: unknown }).code ?? '');
    if (/MISSING_ACTIVITY/i.test(code)) {
      throw new CaptureError('No camera app was found. Film with another camera, then choose the video from your library.');
    }
    if (/PERMISSION/i.test(code)) throw new CaptureError('Camera access is off. Turn it on in Settings to record.', true);
    throw new CaptureError('That video could not be opened. Try again, or choose another one.');
  }
  return r.canceled || !r.assets?.length ? null : toPicked(r.assets[0]);
}

export async function pickFromLibrary(): Promise<PickedVideo | null> {
  if (Platform.OS === 'web') return pickOnWeb(false);
  // Android's photo picker hands over just the chosen video and needs no permission.
  if (Platform.OS !== 'android') {
    const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!perm.granted) {
      throw new CaptureError('Photo access is off. Turn it on in Settings to choose a video.', !perm.canAskAgain);
    }
  }
  return launch(() => ImagePicker.launchImageLibraryAsync({ mediaTypes: ['videos'], allowsEditing: false, quality: 1 }));
}

/** The server takes up to 10 minutes per video. */
const MAX_RECORD_S = 10 * 60;

export async function recordVideo(): Promise<PickedVideo | null> {
  if (Platform.OS === 'web') return pickOnWeb(true);
  if (Platform.OS === 'android' && Number(Platform.Version) < 29) {
    // The picker needs the storage permission there, which this app does not ask for.
    throw new CaptureError('On this Android version, film with your camera app, then choose the video from your library.');
  }
  const perm = await ImagePicker.requestCameraPermissionsAsync();
  if (!perm.granted) {
    throw perm.canAskAgain
      ? new CaptureError('Recording needs the camera. Tap Record video again to allow it.')
      : new CaptureError('Camera access is off. Turn it on in Settings to record.', true);
  }
  return launch(() =>
    ImagePicker.launchCameraAsync({
      mediaTypes: ['videos'],
      videoMaxDuration: MAX_RECORD_S,
      videoQuality: ImagePicker.UIImagePickerControllerQualityType.High,
    }),
  );
}

// ---------------------------------------------------------------------------
// Android may close the app while the camera is open. The video is not lost: the
// picker keeps it until the app asks for it after restarting.

let recovered: PickedVideo | null = null;

/** Looks for a video from a picker that outlived the app. True if one is waiting for takeRecoveredVideo. */
export async function recoverPendingVideo(): Promise<boolean> {
  if (Platform.OS !== 'android') return false;
  try {
    const r = await ImagePicker.getPendingResultAsync();
    if (r && 'assets' in r && !r.canceled && r.assets?.length) recovered = toPicked(r.assets[0]);
  } catch {
    // Nothing to recover.
  }
  return recovered !== null;
}

/** Hands over the recovered video, once. */
export function takeRecoveredVideo(): PickedVideo | null {
  const v = recovered;
  recovered = null;
  return v;
}
