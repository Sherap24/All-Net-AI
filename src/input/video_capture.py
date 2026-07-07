"""Video frame iteration from file or webcam."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Generator, Iterator, Optional

import cv2
import numpy as np


@dataclass
class VideoMetadata:
    """Basic properties of an opened video source."""

    width: int
    height: int
    fps: float
    frame_count: int
    source: str


class VideoCapture:
    """Wrap OpenCV capture for uploaded files or webcam."""

    def __init__(self, source: str | int, max_frames: Optional[int] = None):
        self._cap = cv2.VideoCapture(source)
        if not self._cap.isOpened():
            raise ValueError(f"Could not open video source: {source}")

        self._max_frames = max_frames
        self._frames_read = 0
        w = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = float(self._cap.get(cv2.CAP_PROP_FPS)) or 30.0
        count = int(self._cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if count <= 0:
            count = -1  # webcam / unknown length

        self.metadata = VideoMetadata(
            width=w,
            height=h,
            fps=fps,
            frame_count=count,
            source=str(source),
        )

    def frames(self) -> Generator[tuple[int, np.ndarray], None, None]:
        """Yield (frame_index, BGR frame) until EOF or max_frames."""
        while True:
            if self._max_frames is not None and self._frames_read >= self._max_frames:
                break
            ok, frame = self._cap.read()
            if not ok or frame is None:
                break
            yield self._frames_read, frame
            self._frames_read += 1

    def release(self) -> None:
        self._cap.release()

    def __enter__(self) -> "VideoCapture":
        return self

    def __exit__(self, *args) -> None:
        self.release()


def frames_from_bytes(
    video_bytes: bytes, max_frames: Optional[int] = None
) -> tuple[VideoMetadata, Iterator[tuple[int, np.ndarray]]]:
    """Write uploaded bytes to a temp file and return metadata + frame iterator."""
    import tempfile
    import os

    suffix = ".mp4"
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    try:
        tmp.write(video_bytes)
        tmp.close()
        cap = VideoCapture(tmp.name, max_frames=max_frames)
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
