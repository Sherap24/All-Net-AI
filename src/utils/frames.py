"""Helpers for passing frames to exporters as a map or as legacy pairs."""

from __future__ import annotations

from typing import Iterable, Mapping, Optional, Tuple, Union

import numpy as np

FrameSource = Union[Mapping[int, np.ndarray], Iterable[Tuple[int, np.ndarray]]]


def as_frame_map(frames: Optional[FrameSource]) -> Mapping[int, np.ndarray]:
    """Accept either a frame map or a list of ``(frame_index, frame)`` pairs."""
    if frames is None:
        return {}
    if isinstance(frames, Mapping):
        return frames
    return {int(fi): frame for fi, frame in frames}


def total_frames_of(frames: Optional[FrameSource]) -> int:
    """Number of processed frames behind ``frames`` (legacy lists: max index + 1)."""
    total = getattr(frames, "total_frames", None)
    if total is not None:
        return int(total)
    frame_map = as_frame_map(frames)
    return max(frame_map.keys()) + 1 if len(frame_map) else 0
