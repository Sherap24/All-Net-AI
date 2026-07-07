"""Release-to-rim ball track linkage analysis."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Tuple

import numpy as np
import pandas as pd

from src.utils.scalars import as_bool_flag
from src.vision.hoop_zones import (
    corridor_half_width,
    in_release_corridor,
    in_zone,
)

RELEASE_RADIUS_PX = 110.0
RELEASE_FRAME_BEFORE = 30
RELEASE_FRAME_AFTER = 25
MIN_NON_INTERP_NEAR_RELEASE = 1
TOWARD_RIM_MIN_STEPS = 2


@dataclass
class ReleaseLinkResult:
    linked: bool
    method: str
    valid_near_release: int
    non_interp_near_release: int
    distance_first_ball_to_release: Optional[float]
    distance_first_ball_to_corridor: Optional[float]
    moving_toward_rim: bool
    first_linked_cx: Optional[float]
    first_linked_cy: Optional[float]
    first_linked_frame: Optional[int]


def _is_interpolated(row: pd.Series) -> bool:
    if "interpolated" not in row.index:
        return False
    return as_bool_flag(row["interpolated"])


def _near_point(cx: float, cy: float, pt: Tuple[float, float], radius: float) -> bool:
    return float(np.hypot(cx - pt[0], cy - pt[1])) <= radius


def _moving_toward_rim(
    track: pd.DataFrame,
    rim_center: Tuple[float, float],
    min_steps: int = TOWARD_RIM_MIN_STEPS,
) -> bool:
    if len(track) < min_steps + 1:
        return False
    dists = []
    for _, row in track.iterrows():
        cx, cy = float(row["cx"]), float(row["cy"])
        dists.append(float(np.hypot(cx - rim_center[0], cy - rim_center[1])))
    decreases = sum(1 for i in range(1, len(dists)) if dists[i] < dists[i - 1] - 2.0)
    upward = sum(
        1
        for i in range(1, len(track))
        if float(track.iloc[i]["cy"]) < float(track.iloc[i - 1]["cy"]) - 1.5
    )
    return decreases >= min_steps or upward >= min_steps


def analyze_release_linkage(
    window_ball: pd.DataFrame,
    release_frame: int,
    release_pt: Optional[Tuple[float, float]],
    rim_zone: Dict[str, float],
    hoop_box: Dict[str, float],
) -> ReleaseLinkResult:
    """
    Determine whether post-release ball track links to the shot release.

    Accepts near-release, release-to-rim corridor, or toward-rim motion.
    """
    empty = ReleaseLinkResult(
        linked=False,
        method="not_linked",
        valid_near_release=0,
        non_interp_near_release=0,
        distance_first_ball_to_release=None,
        distance_first_ball_to_corridor=None,
        moving_toward_rim=False,
        first_linked_cx=None,
        first_linked_cy=None,
        first_linked_frame=None,
    )
    if window_ball.empty:
        return empty

    rim_center = (rim_zone["cx"], rim_zone["cy"])
    half_w = corridor_half_width(hoop_box)

    rel_start = release_frame - RELEASE_FRAME_BEFORE
    rel_end = release_frame + RELEASE_FRAME_AFTER
    valid_near_release = 0
    non_interp_near_release = 0

    for _, row in window_ball.iterrows():
        fi = int(row["frame_index"])
        if fi < rel_start or fi > rel_end:
            continue
        cx, cy = float(row["cx"]), float(row["cy"])
        if release_pt is not None and _near_point(cx, cy, release_pt, RELEASE_RADIUS_PX):
            valid_near_release += 1
            if not _is_interpolated(row):
                non_interp_near_release += 1

    post_release = window_ball[window_ball["frame_index"] >= release_frame].sort_values(
        "frame_index"
    )
    if post_release.empty:
        empty.valid_near_release = valid_near_release
        empty.non_interp_near_release = non_interp_near_release
        return empty

    first_ball = post_release.iloc[0]
    fb_cx, fb_cy = float(first_ball["cx"]), float(first_ball["cy"])
    fb_frame = int(first_ball["frame_index"])
    dist_release = (
        float(np.hypot(fb_cx - release_pt[0], fb_cy - release_pt[1]))
        if release_pt is not None
        else None
    )

    in_corridor, dist_corridor = (False, None)
    if release_pt is not None:
        in_corridor, dist_corridor = in_release_corridor(
            fb_cx, fb_cy, release_pt, rim_center, half_w
        )

    toward_rim = _moving_toward_rim(post_release.head(12), rim_center)
    first_at_rim = in_zone(fb_cx, fb_cy, rim_zone, tolerance=15.0)

    # Stage 1: near release on first detection or accumulated evidence
    if release_pt is not None and _near_point(fb_cx, fb_cy, release_pt, RELEASE_RADIUS_PX):
        return ReleaseLinkResult(
            linked=True,
            method="near_release",
            valid_near_release=valid_near_release,
            non_interp_near_release=non_interp_near_release,
            distance_first_ball_to_release=dist_release,
            distance_first_ball_to_corridor=dist_corridor,
            moving_toward_rim=toward_rim,
            first_linked_cx=fb_cx,
            first_linked_cy=fb_cy,
            first_linked_frame=fb_frame,
        )

    if non_interp_near_release >= MIN_NON_INTERP_NEAR_RELEASE:
        near_row = post_release[
            post_release.apply(
                lambda r: release_pt is not None
                and _near_point(float(r["cx"]), float(r["cy"]), release_pt, RELEASE_RADIUS_PX),
                axis=1,
            )
        ]
        if not near_row.empty:
            nr = near_row.iloc[0]
            return ReleaseLinkResult(
                linked=True,
                method="near_release",
                valid_near_release=valid_near_release,
                non_interp_near_release=non_interp_near_release,
                distance_first_ball_to_release=dist_release,
                distance_first_ball_to_corridor=dist_corridor,
                moving_toward_rim=toward_rim,
                first_linked_cx=float(nr["cx"]),
                first_linked_cy=float(nr["cy"]),
                first_linked_frame=int(nr["frame_index"]),
            )

    # Stage 2: trajectory corridor from release toward rim
    if release_pt is not None and in_corridor and not first_at_rim:
        return ReleaseLinkResult(
            linked=True,
            method="trajectory_corridor",
            valid_near_release=valid_near_release,
            non_interp_near_release=non_interp_near_release,
            distance_first_ball_to_release=dist_release,
            distance_first_ball_to_corridor=dist_corridor,
            moving_toward_rim=toward_rim,
            first_linked_cx=fb_cx,
            first_linked_cy=fb_cy,
            first_linked_frame=fb_frame,
        )

    # Stage 3: moving toward rim from release side (not already at rim)
    if toward_rim and not first_at_rim and release_pt is not None:
        if fb_cy > rim_zone["cy"] or dist_release is None or dist_release > 40.0:
            return ReleaseLinkResult(
                linked=True,
                method="trajectory_corridor",
                valid_near_release=valid_near_release,
                non_interp_near_release=non_interp_near_release,
                distance_first_ball_to_release=dist_release,
                distance_first_ball_to_corridor=dist_corridor,
                moving_toward_rim=True,
                first_linked_cx=fb_cx,
                first_linked_cy=fb_cy,
                first_linked_frame=fb_frame,
            )

    if first_at_rim and non_interp_near_release < MIN_NON_INTERP_NEAR_RELEASE:
        return ReleaseLinkResult(
            linked=False,
            method="hoop_only_unlinked",
            valid_near_release=valid_near_release,
            non_interp_near_release=non_interp_near_release,
            distance_first_ball_to_release=dist_release,
            distance_first_ball_to_corridor=dist_corridor,
            moving_toward_rim=toward_rim,
            first_linked_cx=None,
            first_linked_cy=None,
            first_linked_frame=None,
        )

    return ReleaseLinkResult(
        linked=False,
        method="not_linked",
        valid_near_release=valid_near_release,
        non_interp_near_release=non_interp_near_release,
        distance_first_ball_to_release=dist_release,
        distance_first_ball_to_corridor=dist_corridor,
        moving_toward_rim=toward_rim,
        first_linked_cx=None,
        first_linked_cy=None,
        first_linked_frame=None,
    )
