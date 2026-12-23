"""Video frame iteration from file or webcam, with rotation and fps metadata."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Generator, Iterator, Optional

import cv2
import numpy as np

# A stored fps this high usually means a slow-motion file whose real capture
# rate is unknown (phones store 120/240 fps slow-motion clips as such).
FPS_SUSPECT_HIGH = 100.0
FPS_SUSPECT_HIGH_REASON = "stored_fps_high_possible_slow_motion"
FPS_SUSPECT_UNREADABLE_REASON = "stored_fps_unreadable"
DEFAULT_FPS = 30.0

ROTATION_APPLIED_OPENCV = "opencv_auto"
ROTATION_APPLIED_MANUAL = "manual"
ROTATION_APPLIED_NONE = "none"

_ROTATE_CODES = {
    90: cv2.ROTATE_90_CLOCKWISE,
    180: cv2.ROTATE_180,
    270: cv2.ROTATE_90_COUNTERCLOCKWISE,
}


def derive_orientation(width: int, height: int) -> Optional[str]:
    """``landscape``, ``portrait`` or ``square`` for an upright frame; None if size is invalid."""
    if width <= 0 or height <= 0:
        return None
    if width > height:
        return "landscape"
    if height > width:
        return "portrait"
    return "square"


def normalize_rotation(degrees: Any) -> Optional[int]:
    """Map a rotation to 0/90/180/270, or None when it is not a multiple of 90."""
    try:
        value = float(degrees)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value) or value != round(value):
        return None
    value = int(round(value)) % 360
    return value if value % 90 == 0 else None


def fps_suspect_reason(stored_fps: Optional[float]) -> Optional[str]:
    """Why a stored fps cannot be trusted as the capture fps, or None if it looks normal."""
    if stored_fps is None or not math.isfinite(stored_fps) or stored_fps <= 0:
        return FPS_SUSPECT_UNREADABLE_REASON
    if stored_fps >= FPS_SUSPECT_HIGH:
        return FPS_SUSPECT_HIGH_REASON
    return None


def rotate_frame(frame: np.ndarray, rotation_deg: Optional[int]) -> np.ndarray:
    """Rotate clockwise by 0/90/180/270 degrees; identity for 0 or an unknown rotation."""
    code = _ROTATE_CODES.get(rotation_deg or 0)
    return frame if code is None else cv2.rotate(frame, code)


@dataclass
class VideoMeta:
    """Properties of an opened video source.

    ``width``/``height`` describe the frames this module yields (upright, after
    rotation). ``fps`` is what the pipeline uses; when the stored fps is
    unreadable it falls back to ``DEFAULT_FPS`` and ``fps_suspect`` is set.
    ``stored_fps`` is the raw container value.
    """

    width: int
    height: int
    fps: float
    frame_count: int
    source: str
    stored_fps: Optional[float] = None
    coded_width: Optional[int] = None
    coded_height: Optional[int] = None
    rotation_deg: Optional[int] = 0
    rotation_applied_by: str = ROTATION_APPLIED_NONE
    orientation: Optional[str] = None
    fps_suspect: bool = False
    fps_suspect_reason: Optional[str] = None

    def __post_init__(self) -> None:
        if self.orientation is None:
            self.orientation = derive_orientation(self.width, self.height)

    def to_metrics_dict(self) -> Dict[str, Any]:
        """Keys for ``metrics.json``; unknown values are None, never zero."""
        capture_fps: Optional[float]
        if self.fps_suspect:
            capture_fps, source = None, "unknown_suspect_stored_fps"
        else:
            capture_fps, source = float(self.fps), "container_fps"
        return {
            "capture_fps": capture_fps,
            "capture_fps_source": source,
            "stored_fps": self.stored_fps if self.stored_fps and self.stored_fps > 0 else None,
            "video_fps_suspect": self.fps_suspect,
            "video_fps_suspect_reason": self.fps_suspect_reason,
            "orientation": self.orientation,
            "video_rotation_deg": self.rotation_deg,
            "video_rotation_applied_by": self.rotation_applied_by,
            "video_width": self.width,
            "video_height": self.height,
            "video_frame_count": self.frame_count if self.frame_count > 0 else None,
        }


# Existing name; same class with the original positional fields first.
VideoMetadata = VideoMeta


class VideoCapture:
    """Wrap OpenCV capture for uploaded files or webcam.

    Frames come out upright for rotated (portrait phone) files. OpenCV applies
    the container rotation itself (``CAP_PROP_ORIENTATION_AUTO``); when it
    does not, the rotation is applied here so callers never see it either way.
    """

    def __init__(
        self,
        source: str | int,
        max_frames: Optional[int] = None,
        auto_rotate: bool = True,
    ):
        self._cap = cv2.VideoCapture(source)
        if not self._cap.isOpened():
            raise ValueError(f"Could not open video source: {source}")

        self._max_frames = max_frames
        self._frames_read = 0

        # Read the stored (coded) geometry with OpenCV's auto-rotation off.
        self._cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 0)
        coded_w = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        coded_h = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        rotation = normalize_rotation(self._cap.get(cv2.CAP_PROP_ORIENTATION_META))

        opencv_rotates = False
        if auto_rotate and rotation:
            self._cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 1)
            opencv_rotates = bool(self._cap.get(cv2.CAP_PROP_ORIENTATION_AUTO))
        # Verified against the first frame in _upright() for 90/270 rotations.
        self._manual_rotation: Optional[int] = (
            rotation if rotation and not opencv_rotates else None
        )
        self._verify_rotation = bool(opencv_rotates and rotation in (90, 270))

        swapped = rotation in (90, 270)
        width, height = (coded_h, coded_w) if swapped else (coded_w, coded_h)

        stored_fps = float(self._cap.get(cv2.CAP_PROP_FPS))
        suspect = fps_suspect_reason(stored_fps)
        fps = stored_fps if suspect is None or suspect == FPS_SUSPECT_HIGH_REASON else DEFAULT_FPS
        count = int(self._cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if count <= 0:
            count = -1  # webcam / unknown length

        applied = ROTATION_APPLIED_NONE
        if rotation:
            applied = ROTATION_APPLIED_OPENCV if opencv_rotates else ROTATION_APPLIED_MANUAL
        self.metadata = VideoMeta(
            width=width,
            height=height,
            fps=fps,
            frame_count=count,
            source=str(source),
            stored_fps=stored_fps if math.isfinite(stored_fps) else None,
            coded_width=coded_w,
            coded_height=coded_h,
            rotation_deg=rotation,
            rotation_applied_by=applied,
            fps_suspect=suspect is not None,
            fps_suspect_reason=suspect,
        )

    def frames(self) -> Generator[tuple[int, np.ndarray], None, None]:
        """Yield (frame_index, upright BGR frame) until EOF or max_frames."""
        while True:
            if self._max_frames is not None and self._frames_read >= self._max_frames:
                break
            ok, frame = self._cap.read()
            if not ok or frame is None:
                break
            yield self._frames_read, self._upright(frame)
            self._frames_read += 1

    def read_at(self, index: int) -> Optional[np.ndarray]:
        """Seek to ``index`` and return that upright frame, or None (setup preview sampling)."""
        self._cap.set(cv2.CAP_PROP_POS_FRAMES, index)
        ok, frame = self._cap.read()
        return self._upright(frame) if ok and frame is not None else None

    def _upright(self, frame: np.ndarray) -> np.ndarray:
        if self._verify_rotation:
            self._verify_rotation = False
            meta = self.metadata
            if frame.shape[:2] == (meta.coded_height, meta.coded_width) and (
                meta.coded_height != meta.coded_width
            ):
                # OpenCV claimed to rotate but returned the stored orientation.
                self._manual_rotation = meta.rotation_deg
                meta.rotation_applied_by = ROTATION_APPLIED_MANUAL
        return rotate_frame(frame, self._manual_rotation)

    def release(self) -> None:
        self._cap.release()

    def __enter__(self) -> "VideoCapture":
        return self

    def __exit__(self, *args) -> None:
        self.release()


def frames_from_bytes(
    video_bytes: bytes, max_frames: Optional[int] = None, auto_rotate: bool = True
) -> tuple[VideoMeta, Iterator[tuple[int, np.ndarray]]]:
    """Write uploaded bytes to a temp file and return metadata + frame iterator."""
    import tempfile
    import os

    suffix = ".mp4"
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    try:
        tmp.write(video_bytes)
        tmp.close()
        cap = VideoCapture(tmp.name, max_frames=max_frames, auto_rotate=auto_rotate)
        meta = cap.metadata

        def _iter() -> Generator[tuple[int, np.ndarray], None, None]:
            try:
                yield from cap.frames()
            finally:
                cap.release()
                try:
                    os.unlink(tmp.name)
                except OSError:
                    pass

        return meta, _iter()
    except Exception:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass
        raise
