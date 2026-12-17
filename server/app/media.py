"""Image and video helpers: JPEG thumbnails and browser-playable (H.264) MP4s.

OpenCV writes MPEG-4 Part 2 (``mp4v``) video, which iOS/Android/browsers do not
reliably play. ``to_browser_mp4`` transcodes to H.264 + yuv420p + faststart with
ffmpeg (system binary, else the ``imageio-ffmpeg`` wheel). Without ffmpeg the
original file is kept and the caller is told it may not play everywhere.
"""

from __future__ import annotations

import functools
import logging
import shutil
import subprocess
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

log = logging.getLogger("allnet.media")

THUMB_MAX_W = 480
PREVIEW_JPEG_QUALITY = 90
THUMB_JPEG_QUALITY = 80
VIDEO_MAX_W = 1280


@functools.lru_cache(maxsize=1)
def find_ffmpeg() -> Optional[str]:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:  # optional wheel with a bundled static ffmpeg
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        return None


@functools.lru_cache(maxsize=1)
def find_ffprobe() -> Optional[str]:
    return shutil.which("ffprobe")


def write_jpeg(frame_bgr: np.ndarray, dest: Path, max_w: Optional[int] = None, quality: int = 85) -> Path:
    img = frame_bgr
    if max_w and img.shape[1] > max_w:
        scale = max_w / float(img.shape[1])
        img = cv2.resize(img, (max_w, max(1, int(round(img.shape[0] * scale)))), interpolation=cv2.INTER_AREA)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        raise ValueError("could not encode JPEG")
    dest.write_bytes(buf.tobytes())
    return dest


def write_thumbnail(frame_bgr: np.ndarray, dest: Path) -> Path:
    return write_jpeg(frame_bgr, dest, max_w=THUMB_MAX_W, quality=THUMB_JPEG_QUALITY)


def to_browser_mp4(src: Path, dest: Path, timeout_s: float = 900) -> bool:
    """Write an H.264 copy of ``src`` to ``dest``. Returns False if it fell back to a plain copy.

    ffmpeg runs from an argument list (no shell), without stdin, with a timeout.
    """
    src, dest = Path(src), Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    exe = find_ffmpeg()
    if exe and timeout_s > 0:
        cmd = [
            exe, "-nostdin", "-y", "-loglevel", "error", "-i", str(src),
            "-vf", f"scale='trunc(min({VIDEO_MAX_W},iw)/2)*2':-2",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an", str(dest),
        ]
        try:
            subprocess.run(
                cmd, check=True, capture_output=True, timeout=timeout_s, stdin=subprocess.DEVNULL
            )
            if dest.exists() and dest.stat().st_size > 0:
                return True
        except (subprocess.SubprocessError, OSError) as exc:
            log.warning("ffmpeg transcode failed for %s: %s", src.name, exc)
    else:
        log.warning("ffmpeg not found; serving %s as written by OpenCV (mp4v)", src.name)
    shutil.copyfile(src, dest)
    return False
