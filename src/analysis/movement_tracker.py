"""Track body-center movement path and compute path statistics."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from src.vision.pose_tracker import FramePose


@dataclass
class PathPoint:
    frame_index: int
    x: float
    y: float

    def to_dict(self) -> Dict[str, Any]:
        return {"frame_index": self.frame_index, "x": self.x, "y": self.y}


@dataclass
class MovementSummary:
    path_length: float = 0.0
    direction_changes: int = 0
    points: List[PathPoint] = field(default_factory=list)

    def to_path_rows(self) -> List[Dict[str, Any]]:
        return [p.to_dict() for p in self.points]


class MovementTracker:
    """Accumulate hip-midpoint path and simple motion metrics."""

    ANGLE_CHANGE_THRESHOLD_DEG = 45.0
    MIN_SEGMENT_PX = 3.0

    def __init__(self):
        self._points: List[PathPoint] = []
        self._last: Optional[Tuple[float, float]] = None
        self._path_length = 0.0
        self._direction_changes = 0
        self._prev_direction: Optional[Tuple[float, float]] = None

    def update(self, pose: FramePose) -> None:
        if not pose.detected or pose.body_center is None:
            return
        x, y = pose.body_center
        pt = PathPoint(frame_index=pose.frame_index, x=x, y=y)
        self._points.append(pt)

        if self._last is not None:
            dx, dy = x - self._last[0], y - self._last[1]
            dist = math.hypot(dx, dy)
            if dist >= self.MIN_SEGMENT_PX:
                self._path_length += dist
                self._update_direction_changes(dx, dy)
        self._last = (x, y)

    def _update_direction_changes(self, dx: float, dy: float) -> None:
        mag = math.hypot(dx, dy)
        if mag < 1e-6:
            return
        direction = (dx / mag, dy / mag)
        if self._prev_direction is None:
            self._prev_direction = direction
            return
        dot = self._prev_direction[0] * direction[0] + self._prev_direction[1] * direction[1]
        dot = max(-1.0, min(1.0, dot))
        angle_deg = math.degrees(math.acos(dot))
        if angle_deg >= self.ANGLE_CHANGE_THRESHOLD_DEG:
            self._direction_changes += 1
            self._prev_direction = direction

    def summary(self) -> MovementSummary:
        return MovementSummary(
            path_length=self._path_length,
            direction_changes=self._direction_changes,
            points=list(self._points),
        )
