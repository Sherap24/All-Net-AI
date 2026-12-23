// Pure upload rules. Tested in tests/upload-rules.test.ts.

/** GET /sessions/upload-check. `limits` and `used` are missing on older servers. */
export interface UploadAllowance {
  ok: true;
  limits?: { max_upload_mb?: number | null; max_video_s?: number | null; storage_mb?: number | null };
  used?: { storage_mb?: number | null };
}

const MB = 1024 * 1024;
/** From here on, say how big it is before starting. */
export const LARGE_BYTES = 200 * MB;

export function fmtSize(bytes: number | null | undefined): string {
  if (!bytes) return '';
  if (bytes >= 1024 * MB) return `${(bytes / (1024 * MB)).toFixed(1)} GB`;
  return bytes >= 10 * MB ? `${Math.round(bytes / MB)} MB` : `${(bytes / MB).toFixed(1)} MB`;
}

export function isLarge(bytes: number | null | undefined): boolean {
  return !!bytes && bytes >= LARGE_BYTES;
}

/** Why the server would refuse this video after the whole upload, or null. Checked before sending. */
export function uploadProblem(
  video: { size?: number | null; durationMs?: number | null },
  allowance: UploadAllowance | null | undefined,
): string | null {
  const lim = allowance?.limits;
  if (!lim) return null;
  if (video.size && lim.max_upload_mb && video.size > lim.max_upload_mb * MB) {
    return `This video is ${fmtSize(video.size)}. The limit is ${fmtSize(lim.max_upload_mb * MB)}. Trim it, or film at a lower resolution.`;
  }
  // Same tolerance as the server: container durations are rounded.
  const s = video.durationMs ? video.durationMs / 1000 : 0;
  if (s && lim.max_video_s && s > lim.max_video_s * 1.01 + 0.5) {
    return `This video is ${(s / 60).toFixed(1)} minutes long. The limit is ${+(lim.max_video_s / 60).toFixed(1)} minutes. Trim it and choose it again.`;
  }
  const used = allowance?.used?.storage_mb;
  if (video.size && lim.storage_mb && used != null && used * MB + video.size > lim.storage_mb * MB) {
    return 'Your storage on the server is full. Delete an old session to make room.';
  }
  return null;
}
