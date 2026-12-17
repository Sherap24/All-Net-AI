import { Platform } from 'react-native';
import { API_ROOT } from './config';
import { ApiError, getAuthToken, parseError } from './client';
import type { PickedVideo, SessionDetail, UploadMeta } from './types';

export interface UploadHandle {
  promise: Promise<SessionDetail>;
  abort: () => void;
}

/**
 * Multipart upload with progress via XMLHttpRequest (fetch has no upload progress).
 * Native: FormData accepts {uri, name, type}. Web: append the File/Blob.
 */
export function uploadSession(video: PickedVideo, meta: UploadMeta, onProgress: (fraction: number) => void): UploadHandle {
  const xhr = new XMLHttpRequest();
  const promise = new Promise<SessionDetail>((resolve, reject) => {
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

    xhr.open('POST', `${API_ROOT}/sessions`);
    const token = getAuthToken();
    if (token) xhr.setRequestHeader('Authorization', `Bearer ${token}`);
    xhr.setRequestHeader('Accept', 'application/json');
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && e.total > 0) onProgress(Math.min(1, e.loaded / e.total));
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
        reject(await parseError(xhr.status, xhr.responseText));
      }
    };
    xhr.onerror = () => reject(new ApiError(0, 'Upload failed. Check your connection and try again.'));
    xhr.onabort = () => reject(new ApiError(0, 'Upload cancelled.'));
    xhr.send(form);
  });
  return { promise, abort: () => xhr.abort() };
}
