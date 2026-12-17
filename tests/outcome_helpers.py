"""Synthetic ball-track builders shared by outcome regression tests."""

from __future__ import annotations

from typing import Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from src.analysis.ball_tracker import track_ball
from src.analysis.make_miss_detector import detect_shot_outcomes

FPS = 30.0
FRAME_SIZE = (848, 478)
RELEASE_FRAME = 100
RELEASE_POINT = (400.0, 200.0)
# Derived rim/scoring zone for this box is x 453.8-491.2, y 90.9-130.8.
HOOP_BOX = {"x1": 430.0, "y1": 70.0, "x2": 515.0, "y2": 165.0}


def densify(
    waypoints: Sequence[Tuple[float, float]], max_step: float = 12.0
) -> List[Tuple[float, float]]:
    """Insert points so consecutive positions move at most ``max_step`` px."""
    pts: List[Tuple[float, float]] = [tuple(map(float, waypoints[0]))]
    for (ax, ay), (bx, by) in zip(waypoints, waypoints[1:]):
        steps = max(1, int(np.ceil(np.hypot(bx - ax, by - ay) / max_step)))
        for i in range(1, steps + 1):
            t = i / steps
            pts.append((ax + t * (bx - ax), ay + t * (by - ay)))
    return pts


def ball_detections(
    points: Iterable[Tuple[float, float]],
    start_frame: int = RELEASE_FRAME + 1,
    skip_frames: Optional[Iterable[int]] = None,
    extra: Optional[Iterable[Tuple[int, float, float]]] = None,
    fps: float = FPS,
    size: float = 16.0,
) -> pd.DataFrame:
    """One ball detection per frame; ``skip_frames`` drops observations."""
    skip = set(skip_frames or [])
    rows = []
    replaced = {int(f): (x, y) for f, x, y in (extra or [])}
    half = size / 2.0
    for offset, (x, y) in enumerate(points):
        frame = start_frame + offset
        if frame in skip:
            continue
        if frame in replaced:
            x, y = replaced[frame]
        rows.append(
            {
                "frame_index": frame,
                "time_sec": frame / fps,
                "class_name": "ball",
                "confidence": 0.8,
                "x1": x - half,
                "y1": y - half,
                "x2": x + half,
                "y2": y + half,
                "cx": x,
                "cy": y,
                "width": size,
                "height": size,
            }
        )
    return pd.DataFrame(rows)


def evaluate(
    detections: pd.DataFrame,
    end_frame: int = 112,
    fps: float = FPS,
    hoop_box: Optional[dict] = None,
    tracks: Optional[pd.DataFrame] = None,
    **outcome_kwargs,
):
    """Run tracker + outcome logic with a manually confirmed hoop box.

    ``tracks`` replaces the tracker output (for hand-edited track rows);
    ``outcome_kwargs`` are passed to ``detect_shot_outcomes``.
    """
    if tracks is None:
        tracks = track_ball(detections, fps, frame_size=FRAME_SIZE)
    shots = pd.DataFrame(
        [
            {
                "shot_id": 1,
                "start_frame": 95,
                "peak_frame": RELEASE_FRAME,
                "end_frame": end_frame,
                "shooting_side": "right",
            }
        ]
    )
    pose = pd.DataFrame(
        [
            {
                "frame_index": RELEASE_FRAME,
                "right_wrist_x": RELEASE_POINT[0],
                "right_wrist_y": RELEASE_POINT[1],
            }
        ]
    )
    outcomes = detect_shot_outcomes(
        shots,
        tracks,
        detections,
        fps,
        manual_hoop_box=HOOP_BOX if hoop_box is None else hoop_box,
        hoop_detection_method="manual_config",
        ball_detection_method="orange_hsv_fallback",
        pose_df=pose,
        **outcome_kwargs,
    )
    return tracks, outcomes.iloc[0]


# Rises from the release, clears the rim top, drops through the scoring zone
# and continues straight down inside the rim's horizontal bounds.
STRAIGHT_THROUGH = [
    (405, 190),
    (430, 90),
    (446, 60),
    (462, 58),
    (470, 74),
    (472, 100),
    (472, 126),
    (472, 180),
]

# Same entry from above, but leaves the zone toward the lower left: the first
# point below the rim is outside the rim's horizontal bounds.
SIDEWAYS_EXIT = [
    (405, 190),
    (430, 90),
    (446, 60),
    (462, 58),
    (470, 74),
    (470, 100),
    (462, 122),
    (448, 134),
    (430, 150),
    (405, 176),
]

# Reaches rim height short/left of the scoring zone and falls outside it.
CLEAR_MISS = [
    (405, 190),
    (428, 108),
    (434, 96),
    (438, 104),
    (434, 124),
    (428, 150),
    (422, 180),
]
