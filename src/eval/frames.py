"""Frame access for labeling: video properties, seek-by-index, seek consistency check."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence

import cv2
import numpy as np


@dataclass
class VideoInfo:
    path: str
    fps: float
    frame_count: int
    width: int
    height: int

    @property
    def orientation_guess(self) -> str:
        return "portrait" if self.height > self.width else "landscape"


def video_info(path: Path) -> VideoInfo:
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise ValueError(f"could not open video: {path}")
        return VideoInfo(
            path=str(path),
            fps=float(cap.get(cv2.CAP_PROP_FPS) or 0.0),
            frame_count=int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0),
            width=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0),
            height=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0),
        )
    finally:
        cap.release()


def read_frame(cap: "cv2.VideoCapture", index: int) -> Optional[np.ndarray]:
    """Seek to ``index`` (0-based, same numbering as the pipeline) and decode it."""
    if index < 0:
        return None
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(index))
    ok, frame = cap.read()
    return frame if ok else None


def check_seek_consistency(path: Path, indices: Sequence[int], max_abs_diff: float = 2.0) -> List[int]:
    """Return the indices where a seeked frame differs from the sequentially decoded one.

    The pipeline numbers frames by sequential decoding; labels use seeking. An
    empty list means they agree on the sampled frames.
    """
    wanted = sorted({int(i) for i in indices if i >= 0})
    if not wanted:
        return []
    seq = {}
    cap = cv2.VideoCapture(str(path))
    try:
        i = 0
        while i <= wanted[-1]:
            ok, frame = cap.read()
            if not ok:
                break
            if i in wanted:
                seq[i] = frame
            i += 1
        bad = []
        for idx in wanted:
            sought = read_frame(cap, idx)
            ref = seq.get(idx)
            if ref is None or sought is None or ref.shape != sought.shape:
                bad.append(idx)
                continue
            if float(np.mean(cv2.absdiff(ref, sought))) > max_abs_diff:
                bad.append(idx)
        return bad
    finally:
        cap.release()
