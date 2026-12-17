"""Keep only the frames the per-shot exports need, compressed in memory.

The pipeline used to hold every decoded frame in RAM (about 4 GB for a
one-minute 1080p clip). When the caller can re-open the video, the pipeline
now decodes it twice instead: once for analysis and once to render the
annotated video. During the render pass it keeps only the frames that the
debug images and review clips use, JPEG-encoded.
"""

from __future__ import annotations

from typing import Dict, Iterator, Mapping, Optional, Set, Tuple

import cv2
import numpy as np
import pandas as pd

from src.reporting.shot_review import compute_review_window
from src.utils.frames import FrameSource, as_frame_map, total_frames_of  # noqa: F401 (re-export)

DEFAULT_JPEG_QUALITY = 95

class RetainedFrames(Mapping[int, np.ndarray]):
    """Read-only map of frame_index -> BGR frame, stored as JPEG bytes.

    Frames are decoded on access. ``total_frames`` is the number of frames the
    pipeline processed, which can exceed the number of retained frames.
    """

    def __init__(self, total_frames: int = 0, jpeg_quality: int = DEFAULT_JPEG_QUALITY):
        self.total_frames = int(total_frames)
        self._quality = int(jpeg_quality)
        self._data: Dict[int, np.ndarray] = {}

    def add(self, frame_index: int, frame: np.ndarray) -> None:
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, self._quality])
        if not ok:
            raise ValueError(f"could not encode frame {frame_index}")
        self._data[int(frame_index)] = buf

    def __getitem__(self, frame_index: int) -> np.ndarray:
        frame = cv2.imdecode(self._data[int(frame_index)], cv2.IMREAD_COLOR)
        if frame is None:
            raise ValueError(f"could not decode frame {frame_index}")
        return frame

    def __contains__(self, frame_index: object) -> bool:
        try:
            return int(frame_index) in self._data  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return False

    def __iter__(self) -> Iterator[int]:
        return iter(sorted(self._data))

    def __len__(self) -> int:
        return len(self._data)

    @property
    def encoded_bytes(self) -> int:
        return int(sum(buf.nbytes for buf in self._data.values()))


def retained_frame_indices(
    grouped_attempts,
    outcomes_df: Optional[pd.DataFrame],
    fps: float,
    total_frames: int,
) -> Set[int]:
    """Frames used by the debug images and review clips of each attempt.

    Covers the review clip window, the outcome search window (the outcome
    debug image picks a frame from it), and the peak (release) frame.
    """
    outcome_windows: Dict[int, Tuple[int, int]] = {}
    if outcomes_df is not None and not outcomes_df.empty and "shot_id" in outcomes_df.columns:
        for _, row in outcomes_df.iterrows():
            try:
                start = int(row["search_start_frame"])
                end = int(row["search_end_frame"])
            except (KeyError, TypeError, ValueError):
                continue
            outcome_windows[int(row["shot_id"])] = (start, end)

    keep: Set[int] = set()
    last = max(0, int(total_frames) - 1)
    for attempt in grouped_attempts:
        start, end = compute_review_window(attempt, fps, total_frames)
        keep.update(range(start, end + 1))
        keep.add(int(attempt.peak_frame))
        keep.update(range(int(attempt.start_frame), int(attempt.end_frame) + 1))
        window = outcome_windows.get(int(attempt.shot_id))
        if window is not None:
            w_start, w_end = max(0, window[0]), min(last, window[1])
            keep.update(range(w_start, w_end + 1))
    return {i for i in keep if 0 <= i <= last}
