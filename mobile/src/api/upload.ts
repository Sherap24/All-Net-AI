import { Platform } from 'react-native';
import { ApiError, getAuthToken, noServerError, parseError, reportUnauthorized } from './client';
import { apiRoot } from './config';
import type { PickedVideo, SessionDetail, UploadMeta } from './types';

export interface UploadHandle {
  promise: Promise<SessionDetail>;
  abort: () => void;
}

export const UPLOAD_CANCELLED = 'upload_cancelled';

const WATCH_MS = 5000;
/** Give up after this long with no bytes moving, or with no answer once everything is sent. */
const STALL_TICKS = 90000 / WATCH_MS;
const FINISH_TICKS = 300000 / WATCH_MS;

/**
 * Multipart upload with progress via XMLHttpRequest (fetch has no upload progress).
 * Native: FormData accepts {uri, name, type}. Web: append the File/Blob.
 * `onProgress(1)` means every byte is sent; the server still has to check and store the video.
 */
export function uploadSession(video: PickedVideo, meta: UploadMeta, onProgress: (fraction: number) => void): UploadHandle {
  const xhr = new XMLHttpRequest();
  let watch: ReturnType<typeof setInterval> | undefined;
  let stalled = false;
  const promise = new Promise<SessionDetail>((resolve, reject) => {
    const root = apiRoot();
    const token = getAuthToken();
    if (root === null) {
      reject(noServerError());
      return;
    }
    const form = new FormData();
    if (Platform.OS === 'web') {
      if (!video.file) {
        reject(new ApiError(400, 'No file data to upload.'));
        return;
      }
      form.append('file', video.file as Blob, video.name);
    } else {
      // React Native's FormData understands this shape.
      form.append('file', { uri: video.uri, name: video.name, type: video.type } as unknown as Blob);
    }
    (Object.keys(meta) as Array<keyof UploadMeta>).forEach((k) => {
      const v = meta[k];
      if (v !== undefined && v !== null && String(v).trim() !== '') form.append(k, String(v));
    });

    // Counted in ticks rather than wall time, so a suspended app is not mistaken for a stall.
    let idle = 0;
    let sent = false;
    watch = setInterval(() => {
      idle += 1;
      if (idle >= (sent ? FINISH_TICKS : STALL_TICKS)) {
        stalled = true;
        xhr.abort();
      }
    }, WATCH_MS);

    xhr.open('POST', `${root}/sessions`);
    if (token) xhr.setRequestHeader('Authorization', `Bearer ${token}`);
    xhr.setRequestHeader('Accept', 'application/json');
    xhr.upload.onprogress = (e) => {
      idle = 0;
      if (e.lengthComputable && e.total > 0) {
        sent = e.loaded >= e.total;
        onProgress(Math.min(1, e.loaded / e.total));
      }
    };
    xhr.onload = async () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress(1);
        try {
          resolve(JSON.parse(xhr.responseText) as SessionDetail);
        } catch {
          reject(new ApiError(xhr.status, 'Unexpected server response.'));
        }
      } else {
        const err = await parseError(xhr.status, xhr.responseText);
        if (xhr.status === 401) reportUnauthorized(token);
        reject(err);
      }
    };
    xhr.onerror = () => reject(new ApiError(0, 'The upload was interrupted. Your video is still here.'));
    xhr.onabort = () =>
      reject(
        stalled
          ? new ApiError(0, 'The upload stopped moving. Check your connection. Your video is still here.')
          : new ApiError(0, 'Upload cancelled.', UPLOAD_CANCELLED),
      );
    xhr.send(form);
  }).finally(() => clearInterval(watch));
  return { promise, abort: () => xhr.abort() };
}
