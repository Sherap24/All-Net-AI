"""Build cumulative session HUD state for per-frame video overlay."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

import pandas as pd

from src.analysis.shot_detector import GroupedShotAttempt
from src.vision.pose_tracker import FramePose


@dataclass
class HudSnapshot:
    attempts: int
    makes_display: str
    misses_display: str
    fg_pct_display: str
    tracking_label: str
    uncertain_display: Optional[str] = None


def hud_at_frame(
    frame_index: int,
    grouped_attempts: List[GroupedShotAttempt],
    outcomes: Optional[pd.DataFrame],
    pose: FramePose,
    outcomes_enabled: bool,
) -> HudSnapshot:
    """
    Cumulative HUD values visible at a given frame.

    Makes/misses update only when a known outcome (made/missed) is resolved.
    Uncertain outcomes are not counted as misses. FG% uses known outcomes only.
    """
    attempts = sum(1 for g in grouped_attempts if g.peak_frame <= frame_index)

    if outcomes is None or outcomes.empty:
        return HudSnapshot(
            attempts=attempts,
            makes_display="N/A",
            misses_display="N/A",
            fg_pct_display="N/A",
            tracking_label=_tracking_label(pose),
            uncertain_display=None,
        )

    resolved = outcomes[outcomes["outcome_frame"] <= frame_index]
    makes = int((resolved["outcome"] == "made").sum())
    misses = int((resolved["outcome"] == "missed").sum())
    uncertain_resolved = int((resolved["outcome"] == "uncertain").sum())

    total_known = makes + misses
    if outcomes_enabled and total_known > 0:
        makes_display = str(makes)
        misses_display = str(misses)
        fg_display = f"{100.0 * makes / total_known:.1f}%"
    elif outcomes_enabled:
        makes_display = "0"
        misses_display = "0"
        fg_display = "N/A"
    else:
        makes_display = "N/A"
        misses_display = "N/A"
        fg_display = "N/A"

    uncertain_display = None
    if uncertain_resolved > 0:
        uncertain_display = f"Uncertain: {uncertain_resolved}"

    return HudSnapshot(
        attempts=attempts,
        makes_display=makes_display,
        misses_display=misses_display,
        fg_pct_display=fg_display,
        tracking_label=_tracking_label(pose),
        uncertain_display=uncertain_display,
    )


def _tracking_label(pose: FramePose) -> str:
    if pose.detected:
        return f"Pose Q:{pose.tracking_quality:.2f}"
    return "Pose: not detected"
