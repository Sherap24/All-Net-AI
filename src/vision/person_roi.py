"""Fixed-camera person region proposal (no extra model).

MediaPipe Pose finds the person with a detector that sees the whole frame
shrunk to a small square. A player who is only ~10% of the frame height (the
normal case for a fixed camera that also has to see the hoop) is missed, so the
pose overlay disappears even though the person is plainly visible.

For a fixed camera the player is the moving foreground. This module proposes a
padded region around that foreground so the pose model can be re-run on an
enlarged crop of the player. It only proposes where to look; it never reports
a pose itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

import cv2
import numpy as np


@dataclass(frozen=True)
class Roi:
    x1: int
    y1: int
    x2: int
    y2: int

    @property
    def width(self) -> int:
        return self.x2 - self.x1

    @property
    def height(self) -> int:
        return self.y2 - self.y1

    def as_tuple(self) -> Tuple[int, int, int, int]:
        return (self.x1, self.y1, self.x2, self.y2)

    def contains(self, x: float, y: float) -> bool:
        return self.x1 <= x <= self.x2 and self.y1 <= y <= self.y2


def expand_roi(
    roi: Roi, frame_w: int, frame_h: int, pad_x: float = 0.6, pad_y: float = 0.25
) -> Roi:
    """Pad a tight foreground box so limbs, ball and head fit, clipped to the frame."""
    px, py = int(round(roi.width * pad_x)), int(round(roi.height * pad_y))
    return Roi(
        max(0, roi.x1 - px),
        max(0, roi.y1 - py),
        min(frame_w, roi.x2 + px),
        min(frame_h, roi.y2 + py),
    )


class PersonROIProposer:
    """Track the moving foreground blob that looks like a standing person."""

    def __init__(
        self,
        max_side: int = 480,
        min_height_px: int = 40,
        min_area_px: int = 250,
        min_aspect: float = 0.8,
        max_frame_fraction: float = 0.5,
        warmup_frames: int = 30,
        hold_frames: int = 20,
        learning_rate: float = 0.002,
    ):
        self._bgs = cv2.createBackgroundSubtractorMOG2(
            history=500, varThreshold=32, detectShadows=False
        )
        self.max_side = max_side
        self.min_height_px = min_height_px
        self.min_area_px = min_area_px
        self.min_aspect = min_aspect
        self.max_frame_fraction = max_frame_fraction
        self.warmup_frames = warmup_frames
        self.hold_frames = hold_frames
        self.learning_rate = learning_rate
        self._seen = 0
        self._last: Optional[Roi] = None
        self._last_age = 10**9

    def observe(self, frame_bgr: np.ndarray) -> Optional[Roi]:
        """Feed one frame; return the person's tight box in full-frame pixels."""
        h, w = frame_bgr.shape[:2]
        scale = min(1.0, self.max_side / float(max(h, w)))
        small = cv2.resize(frame_bgr, None, fx=scale, fy=scale) if scale < 1.0 else frame_bgr
        fg = self._bgs.apply(small, learningRate=self.learning_rate)
        self._seen += 1
        self._last_age += 1
        if self._seen <= self.warmup_frames:
            return None

        fg = (fg > 0).astype(np.uint8)
        fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
        n, _, stats, centroids = cv2.connectedComponentsWithStats(fg)
        sh, sw = fg.shape[:2]
        best, best_score = None, -1.0
        for k in range(1, n):
            x, y, bw, bh, area = (int(v) for v in stats[k])
            if area < self.min_area_px * scale * scale or bh < self.min_height_px * scale:
                continue
            if area > self.max_frame_fraction * sw * sh:
                continue  # global change (camera shake / lighting), not a person
            if bh / float(max(bw, 1)) < self.min_aspect:
                continue
            score = float(area)
            if self._last is not None and self._last_age <= self.hold_frames:
                cx, cy = x + bw / 2.0, y + bh / 2.0
                lx = (self._last.x1 + self._last.x2) / 2.0 * scale
                ly = (self._last.y1 + self._last.y2) / 2.0 * scale
                dist = ((cx - lx) ** 2 + (cy - ly) ** 2) ** 0.5
                score = area / (1.0 + dist / max(sw, sh) * 4.0)  # prefer continuity
            if score > best_score:
                best, best_score = (x, y, bw, bh), score
        if best is not None:
            x, y, bw, bh = best
            roi = Roi(
                int(x / scale), int(y / scale), int((x + bw) / scale), int((y + bh) / scale)
            )
            self._last, self._last_age = roi, 0
            return roi
        if self._last is not None and self._last_age <= self.hold_frames:
            return self._last
        return None
