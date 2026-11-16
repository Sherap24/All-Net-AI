"""Conservative make/miss estimation from ball tracks and hoop detections."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from src.analysis.release_link import ReleaseLinkResult, analyze_release_linkage
from src.utils.scalars import as_bool_flag, as_float
from src.vision.hoop_zones import (
    RIM_ZONE_TOLERANCE_PX,
    ball_crosses_scoring_zone,
    hoop_box_with_centers,
    in_zone,
    resolve_rim_scoring_zone,
)

HOOP_LIKE_CLASSES = {"hoop", "rim", "basket", "backboard"}
PRE_WINDOW_SEC = 0.5
POST_WINDOW_SEC = 2.0
MIN_HOOP_DETECTIONS = 2
MIN_NON_INTERP_NEAR_HOOP = 4
MIN_CONSECUTIVE_IN_RIM = 2
MIN_DOWNWARD_VY = 1.0
APPROACH_DISTANCE_MULT = 2.2
MANUAL_HOOP_CONFIDENCE = 0.75
RIM_JUMP_WINDOW = 3
MAX_INTERP_RATIO_FOR_OUTCOME = 0.45
ENTRY_ABOVE_MARGIN_PX = 8.0
# Longest allowed time between the last observed in-zone point and the first
# observed point below the rim for a made call.
MAX_EXIT_DELAY_SEC = 0.3

REASON_NO_VALIDATED_HOOP = "uncertain: no validated hoop"

OUTCOME_CSV_COLUMNS = [
    "shot_id",
    "attempt_start_frame",
    "release_frame",
    "attempt_end_frame",
    "search_start_frame",
    "search_end_frame",
    "outcome",
    "outcome_confidence",
    "outcome_frame",
    "make_miss_reason",
    "hoop_x1",
    "hoop_y1",
    "hoop_x2",
    "hoop_y2",
    "rim_x1",
    "rim_y1",
    "rim_x2",
    "rim_y2",
    "ball_track_confidence",
    "hoop_confidence",
    "release_linked_track",
    "valid_points_near_release",
    "valid_points_near_hoop",
    "non_interpolated_points_near_hoop",
    "used_interpolation_for_outcome",
    "release_link_method",
    "distance_first_ball_to_release",
    "distance_first_ball_to_corridor",
    "moving_toward_rim",
]


def _empty_outcomes_df() -> pd.DataFrame:
    return pd.DataFrame(columns=OUTCOME_CSV_COLUMNS)


def _stable_hoop_box(hoop_dets: pd.DataFrame) -> Tuple[Optional[Dict[str, float]], float]:
    if hoop_dets.empty:
        return None, 0.0
    box = hoop_box_with_centers(
        {
            "x1": float(hoop_dets["x1"].median()),
            "y1": float(hoop_dets["y1"].median()),
            "x2": float(hoop_dets["x2"].median()),
            "y2": float(hoop_dets["y2"].median()),
        }
    )
    return box, float(hoop_dets["confidence"].mean())


def _hoop_from_manual(manual_box: Dict[str, float]) -> Tuple[Dict[str, float], float]:
    return hoop_box_with_centers(manual_box), MANUAL_HOOP_CONFIDENCE


def _observed_ball_tracks(ball_tracks: pd.DataFrame) -> pd.DataFrame:
    """Observed, accepted detections only (``track_valid == 1``)."""
    if ball_tracks.empty:
        return ball_tracks
    if "track_valid" in ball_tracks.columns:
        return ball_tracks[ball_tracks["track_valid"] == 1].copy()
    return ball_tracks.copy()


def _usable_ball_tracks(ball_tracks: pd.DataFrame) -> pd.DataFrame:
    """
    Observed plus interpolated points, still distinguishable by ``interpolated``.

    Interpolated points are kept so the outcome logic can see when the
    estimated path crosses the rim without observation. Rows that are only a
    rejected detection (not observed, not interpolated) are excluded.
    """
    if ball_tracks.empty:
        return ball_tracks
    keep = pd.Series(True, index=ball_tracks.index)
    if "track_valid" in ball_tracks.columns:
        keep = ball_tracks["track_valid"] == 1
        if "interpolated" in ball_tracks.columns:
            keep = keep | (ball_tracks["interpolated"] == 1)
    return ball_tracks[keep].copy()


def _is_interpolated(row: pd.Series) -> bool:
    if "interpolated" not in row.index:
        return False
    return as_bool_flag(row["interpolated"])


def _release_point(
    pose_df: Optional[pd.DataFrame],
    release_frame: int,
    shooting_side: str,
) -> Optional[Tuple[float, float]]:
    if pose_df is None or pose_df.empty:
        return None
    rows = pose_df[pose_df["frame_index"] == release_frame]
    if rows.empty:
        return None
    row = rows.iloc[0]
    side = shooting_side if shooting_side in ("left", "right") else "right"
    wx = as_float(row.get(f"{side}_wrist_x"))
    wy = as_float(row.get(f"{side}_wrist_y"))
    if wx is None or wy is None:
        for s in ("right", "left"):
            wx = as_float(row.get(f"{s}_wrist_x"))
            wy = as_float(row.get(f"{s}_wrist_y"))
            if wx is not None and wy is not None:
                break
    if wx is None or wy is None:
        return None
    return wx, wy


def _near_rim_zone(cx: float, cy: float, rim_zone: Dict[str, float]) -> bool:
    if in_zone(cx, cy, rim_zone, tolerance=RIM_ZONE_TOLERANCE_PX):
        return True
    dist = float(np.hypot(cx - rim_zone["cx"], cy - rim_zone["cy"]))
    rim_w = rim_zone["x2"] - rim_zone["x1"]
    return dist <= rim_w * APPROACH_DISTANCE_MULT


def _count_hoop_points(post_release: pd.DataFrame, rim_zone: Dict[str, float]) -> Tuple[int, int]:
    valid_near_hoop = 0
    non_interp_near_hoop = 0
    for _, row in post_release.iterrows():
        cx, cy = float(row["cx"]), float(row["cy"])
        if _near_rim_zone(cx, cy, rim_zone):
            valid_near_hoop += 1
            if not _is_interpolated(row):
                non_interp_near_hoop += 1
    return valid_near_hoop, non_interp_near_hoop


def _has_rejected_jump_between(
    ball_tracks: pd.DataFrame,
    first_frame: int,
    last_frame: int,
    window: int = RIM_JUMP_WINDOW,
) -> bool:
    """True when a detection was rejected within ``window`` frames of the span."""
    if ball_tracks.empty or "rejected_jump" not in ball_tracks.columns:
        return False
    nearby = ball_tracks[
        (ball_tracks["frame_index"] >= first_frame - window)
        & (ball_tracks["frame_index"] <= last_frame + window)
    ]
    return bool((nearby["rejected_jump"] == 1).any())


def _frames_contiguous(usable: pd.DataFrame, first_frame: int, last_frame: int) -> bool:
    """True when every frame in [first_frame, last_frame] has a usable point."""
    have = set(
        usable.loc[
            (usable["frame_index"] >= first_frame)
            & (usable["frame_index"] <= last_frame),
            "frame_index",
        ].astype(int)
    )
    return all(fi in have for fi in range(int(first_frame), int(last_frame) + 1))


def _max_consecutive(frames: List[int]) -> int:
    if not frames:
        return 0
    frames = sorted(frames)
    best = cur = 1
    for i in range(1, len(frames)):
        if frames[i] == frames[i - 1] + 1:
            cur += 1
            best = max(best, cur)
        else:
            cur = 1
    return best


def _entered_rim_from_above(
    post_release: pd.DataFrame,
    usable: pd.DataFrame,
    rim_zone: Dict[str, float],
    first_cross_frame: int,
) -> bool:
    """
    True only when the observed entry into the scoring zone came from above.

    Uses the last observed point before the first observed in-zone point:
    it must be above the rim's top line, the ball must be moving down into the
    zone, the path must cross the rim's top line inside the rim's horizontal
    bounds, and there must be no unobserved hole between the two points.
    An earlier high point followed by a side or from-below entry does not count.
    """
    before = post_release[post_release["frame_index"] < first_cross_frame]
    first_rows = post_release[post_release["frame_index"] == first_cross_frame]
    if before.empty or first_rows.empty:
        return False
    prev = before.sort_values("frame_index").iloc[-1]
    first = first_rows.iloc[0]
    prev_frame = int(prev["frame_index"])
    px, py = float(prev["cx"]), float(prev["cy"])
    fx, fy = float(first["cx"]), float(first["cy"])
    top = rim_zone["y1"]
    if py >= top - ENTRY_ABOVE_MARGIN_PX:
        return False
    if (fy - py) / max(first_cross_frame - prev_frame, 1) < MIN_DOWNWARD_VY:
        return False
    if not _frames_contiguous(usable, prev_frame, first_cross_frame):
        return False
    if fy >= top:
        t = (top - py) / (fy - py)
        x_at_top = px + t * (fx - px)
    else:
        x_at_top = fx
    return (
        rim_zone["x1"] - RIM_ZONE_TOLERANCE_PX
        <= x_at_top
        <= rim_zone["x2"] + RIM_ZONE_TOLERANCE_PX
    )


def _apply_link_fields(base: Dict[str, Any], link: ReleaseLinkResult) -> None:
    base["release_linked_track"] = int(link.linked)
    base["valid_points_near_release"] = link.valid_near_release
    base["release_link_method"] = link.method
    base["distance_first_ball_to_release"] = (
        round(link.distance_first_ball_to_release, 2)
        if link.distance_first_ball_to_release is not None
        else np.nan
    )
    base["distance_first_ball_to_corridor"] = (
        round(link.distance_first_ball_to_corridor, 2)
        if link.distance_first_ball_to_corridor is not None
        else np.nan
    )
    base["moving_toward_rim"] = int(link.moving_toward_rim)


def _base_row(
    shot_id: int,
    start_frame: int,
    release_frame: int,
    end_frame: int,
    win_start: int,
    win_end: int,
) -> Dict[str, Any]:
    return {
        "shot_id": shot_id,
        "attempt_start_frame": start_frame,
        "release_frame": release_frame,
        "attempt_end_frame": end_frame,
        "search_start_frame": win_start,
        "search_end_frame": win_end,
        "outcome": "uncertain",
        "outcome_confidence": 0.0,
        "outcome_frame": release_frame,
        "make_miss_reason": "",
        "hoop_x1": np.nan,
        "hoop_y1": np.nan,
        "hoop_x2": np.nan,
        "hoop_y2": np.nan,
        "rim_x1": np.nan,
        "rim_y1": np.nan,
        "rim_x2": np.nan,
        "rim_y2": np.nan,
        "ball_track_confidence": 0.0,
        "hoop_confidence": 0.0,
        "release_linked_track": 0,
        "valid_points_near_release": 0,
        "valid_points_near_hoop": 0,
        "non_interpolated_points_near_hoop": 0,
        "used_interpolation_for_outcome": 0,
        "release_link_method": "not_linked",
        "distance_first_ball_to_release": np.nan,
        "distance_first_ball_to_corridor": np.nan,
        "moving_toward_rim": 0,
    }


def _evaluate_shot(
    shot_row: pd.Series,
    ball_tracks: pd.DataFrame,
    hoop_dets: pd.DataFrame,
    fps: float,
    manual_hoop_box: Optional[Dict[str, float]],
    hoop_detection_method: str,
    pose_df: Optional[pd.DataFrame] = None,
    manual_rim_zone: Optional[Dict[str, float]] = None,
    hoop_unavailable_reason: Optional[str] = None,
) -> Dict[str, Any]:
    shot_id = int(shot_row["shot_id"])
    start_frame = int(shot_row["start_frame"])
    release_frame = int(shot_row["peak_frame"])
    end_frame = int(shot_row["end_frame"])
    shooting_side = str(shot_row.get("shooting_side", "right"))

    pre = int(round(PRE_WINDOW_SEC * fps))
    post = int(round(POST_WINDOW_SEC * fps))
    win_start = max(0, start_frame - pre)
    win_end = end_frame + post

    base = _base_row(shot_id, start_frame, release_frame, end_frame, win_start, win_end)

    hoop_box: Optional[Dict[str, float]] = None
    hoop_conf = 0.0

    if manual_hoop_box is not None and hoop_detection_method == "manual_config":
        hoop_box, hoop_conf = _hoop_from_manual(manual_hoop_box)
    else:
        window_hoops = hoop_dets[
            (hoop_dets["frame_index"] >= win_start)
            & (hoop_dets["frame_index"] <= win_end)
        ]
        hoop_box, hoop_conf = _stable_hoop_box(window_hoops)
        if hoop_box is None or len(window_hoops) < MIN_HOOP_DETECTIONS:
            if manual_hoop_box is not None:
                hoop_box, hoop_conf = _hoop_from_manual(manual_hoop_box)
            else:
                base["make_miss_reason"] = _hoop_unavailable_text(hoop_unavailable_reason)
                return base

    rim_zone = resolve_rim_scoring_zone(hoop_box, manual_rim_zone)
    if rim_zone is None:
        base["make_miss_reason"] = _hoop_unavailable_text(hoop_unavailable_reason)
        return base

    base["hoop_confidence"] = round(hoop_conf, 4)
    base["hoop_x1"] = round(hoop_box["x1"], 2)
    base["hoop_y1"] = round(hoop_box["y1"], 2)
    base["hoop_x2"] = round(hoop_box["x2"], 2)
    base["hoop_y2"] = round(hoop_box["y2"], 2)
    base["rim_x1"] = round(rim_zone["x1"], 2)
    base["rim_y1"] = round(rim_zone["y1"], 2)
    base["rim_x2"] = round(rim_zone["x2"], 2)
    base["rim_y2"] = round(rim_zone["y2"], 2)

    # Observed points carry the evidence. Interpolated points are kept in a
    # separate, still-flagged view so the logic can tell when the estimated
    # path crosses the rim without being observed.
    observed = _observed_ball_tracks(ball_tracks)
    usable = _usable_ball_tracks(ball_tracks)
    window_ball = observed[
        (observed["frame_index"] >= win_start) & (observed["frame_index"] <= win_end)
    ]
    post_release = window_ball[window_ball["frame_index"] >= release_frame].sort_values(
        "frame_index"
    )
    post_usable = usable[
        (usable["frame_index"] >= release_frame) & (usable["frame_index"] <= win_end)
    ].sort_values("frame_index")

    release_pt = _release_point(pose_df, release_frame, shooting_side)
    link = analyze_release_linkage(
        window_ball, release_frame, release_pt, rim_zone, hoop_box
    )
    _apply_link_fields(base, link)

    valid_near_hoop, non_interp_near_hoop = _count_hoop_points(post_usable, rim_zone)
    base["valid_points_near_hoop"] = valid_near_hoop
    base["non_interpolated_points_near_hoop"] = non_interp_near_hoop

    # Stage 1: observed post-release ball detections
    if post_release.empty:
        base["make_miss_reason"] = "uncertain: insufficient valid ball track near hoop"
        return base

    ball_conf = float(
        post_release["smoothed_confidence"].mean()
        if "smoothed_confidence" in post_release.columns
        else post_release["confidence"].mean()
    )
    base["ball_track_confidence"] = round(ball_conf, 4)

    # Stage 2: release linkage
    if not link.linked:
        base["make_miss_reason"] = "uncertain: ball track not linked to release"
        base["outcome_confidence"] = round(min(0.3, hoop_conf * 0.15), 4)
        return base

    # Stage 3: approach rim/scoring zone
    if non_interp_near_hoop < MIN_NON_INTERP_NEAR_HOOP:
        base["make_miss_reason"] = "uncertain: insufficient valid ball track near hoop"
        base["outcome_confidence"] = round(min(0.35, hoop_conf * 0.2 + ball_conf * 0.1), 4)
        return base

    rim_bottom = rim_zone["y2"]
    below_margin = (rim_zone["y2"] - rim_zone["y1"]) * 0.25
    below_line = rim_bottom + below_margin
    x_lo = rim_zone["x1"] - RIM_ZONE_TOLERANCE_PX
    x_hi = rim_zone["x2"] + RIM_ZONE_TOLERANCE_PX

    def _uncertain(reason: str, conf: float) -> Dict[str, Any]:
        base["make_miss_reason"] = reason
        base["outcome_confidence"] = round(conf, 4)
        return base

    low_conf = min(0.32, hoop_conf * 0.15 + ball_conf * 0.1)

    # Stage 4: scoring-zone evidence, observed and interpolated kept apart.
    non_interp_in_rim: List[int] = []
    interp_in_rim: List[int] = []
    downward_non_interp = False
    # Observed points after the first observed zone entry, in order:
    # (frame, cx, cy, in_zone)
    after_entry: List[Tuple[int, float, float, bool]] = []

    for _, brow in post_usable.iterrows():
        fi = int(brow["frame_index"])
        cx, cy = float(brow["cx"]), float(brow["cy"])
        interp = _is_interpolated(brow)
        crosses = ball_crosses_scoring_zone(cx, cy, rim_zone, RIM_ZONE_TOLERANCE_PX)
        if interp:
            if crosses:
                interp_in_rim.append(fi)
            continue
        if crosses:
            non_interp_in_rim.append(fi)
            vy = as_float(brow.get("vertical_velocity_px_per_frame"))
            if vy is not None and vy >= MIN_DOWNWARD_VY:
                downward_non_interp = True
        if non_interp_in_rim:
            after_entry.append((fi, cx, cy, crosses))

    # Interpolation alone cannot establish (or rule out) a rim crossing.
    used_interp = len(interp_in_rim) > 0 and len(non_interp_in_rim) == 0
    if non_interp_in_rim and interp_in_rim:
        total_rim = len(non_interp_in_rim) + len(interp_in_rim)
        used_interp = len(interp_in_rim) / total_rim > MAX_INTERP_RATIO_FOR_OUTCOME
    base["used_interpolation_for_outcome"] = int(used_interp)
    if used_interp:
        return _uncertain(
            "uncertain: ambiguous ball trajectory "
            "(scoring-zone crossing relies on interpolated points)",
            low_conf,
        )

    if non_interp_in_rim:
        first_cross = non_interp_in_rim[0]
        last_in_zone = non_interp_in_rim[-1]

        # First observed point below the rim after entry, and whether the ball
        # was observed leaving the zone any other way before that.
        exit_pt: Optional[Tuple[int, float, float]] = None
        left_zone_not_below = False
        for fi, cx, cy, crosses in after_entry:
            if crosses:
                continue
            if cy > below_line:
                exit_pt = (fi, cx, cy)
                break
            if cy > rim_bottom and x_lo <= cx <= x_hi:
                # Directly under the rim, between the zone and the below line:
                # still on the way out through the bottom.
                continue
            left_zone_not_below = True

        span_end = exit_pt[0] if exit_pt is not None else last_in_zone
        if _has_rejected_jump_between(ball_tracks, first_cross, span_end):
            return _uncertain(
                "uncertain: ambiguous ball trajectory (rejected ball jump near rim)",
                min(0.32, hoop_conf * 0.15),
            )

        exit_in_bounds = exit_pt is not None and x_lo <= exit_pt[1] <= x_hi
        if exit_pt is not None and (not exit_in_bounds or left_zone_not_below):
            return _uncertain(
                "uncertain: ball entered scoring zone but exited outside rim bounds",
                low_conf,
            )
        if left_zone_not_below:
            return _uncertain(
                "uncertain: ball entered scoring zone but left it without "
                "passing below the rim",
                low_conf,
            )
        if exit_pt is None:
            return _uncertain(
                "uncertain: ambiguous ball trajectory "
                "(no observed exit below the rim)",
                low_conf,
            )

        entered_from_above = _entered_rim_from_above(
            post_release, post_usable, rim_zone, first_cross
        )
        if not entered_from_above:
            return _uncertain(
                "uncertain: ambiguous ball trajectory "
                "(no observed entry from above the rim)",
                low_conf,
            )

        if not _frames_contiguous(post_usable, first_cross, exit_pt[0]):
            return _uncertain(
                "uncertain: ambiguous ball trajectory "
                "(unobserved gap during rim passage)",
                low_conf,
            )

        consecutive_in_rim = _max_consecutive(non_interp_in_rim)
        max_exit_delay = max(4, int(round(MAX_EXIT_DELAY_SEC * fps)))
        exit_prompt = exit_pt[0] - last_in_zone <= max_exit_delay
        link_ok = link.method == "near_release" or (
            link.method == "trajectory_corridor" and consecutive_in_rim >= 3
        )
        if (
            consecutive_in_rim >= MIN_CONSECUTIVE_IN_RIM
            and downward_non_interp
            and exit_prompt
            and link_ok
        ):
            conf = min(0.82, 0.4 + hoop_conf * 0.2 + ball_conf * 0.2)
            base.update(
                {
                    "outcome": "made",
                    "outcome_confidence": round(conf, 4),
                    "outcome_frame": first_cross,
                    "make_miss_reason": (
                        "made: ball entered scoring zone from above with downward "
                        "motion and continued below rim within rim bounds"
                    ),
                }
            )
            return base

        return _uncertain(
            "uncertain: ambiguous ball trajectory "
            "(scoring-zone passage evidence too weak for a made call)",
            min(0.35, hoop_conf * 0.2 + ball_conf * 0.12),
        )

    # Stage 5: missed. Requires positive, continuous evidence that the ball
    # reached rim height near the hoop and then fell below the rim without any
    # observed or interpolated point in the scoring zone. A track that just
    # ends, or has a hole while passing rim height, stays uncertain.
    near_obs = [
        (int(r["frame_index"]), float(r["cx"]), float(r["cy"]))
        for _, r in post_release.iterrows()
        if _near_rim_zone(float(r["cx"]), float(r["cy"]), rim_zone)
    ]
    at_height = [p for p in near_obs if p[2] <= rim_bottom]
    below_pt: Optional[Tuple[int, float, float]] = None
    last_at_height: Optional[Tuple[int, float, float]] = None
    if at_height:
        first_at_height_frame = at_height[0][0]
        for _, r in post_release.iterrows():
            fi = int(r["frame_index"])
            if fi <= first_at_height_frame:
                continue
            if float(r["cy"]) > below_line:
                below_pt = (fi, float(r["cx"]), float(r["cy"]))
                break
        if below_pt is not None:
            prior = [p for p in at_height if p[0] < below_pt[0]]
            last_at_height = prior[-1] if prior else None

    if below_pt is not None and last_at_height is not None:
        if _has_rejected_jump_between(ball_tracks, last_at_height[0], below_pt[0]):
            return _uncertain(
                "uncertain: ambiguous ball trajectory (rejected ball jump near rim)",
                min(0.32, hoop_conf * 0.15),
            )
        if _frames_contiguous(post_usable, last_at_height[0], below_pt[0]):
            conf = min(0.62, 0.32 + hoop_conf * 0.15 + ball_conf * 0.12)
            base.update(
                {
                    "outcome": "missed",
                    "outcome_confidence": round(conf, 4),
                    "outcome_frame": below_pt[0],
                    "make_miss_reason": (
                        "missed: ball reached rim height near hoop and fell below "
                        "the rim without entering the scoring zone"
                    ),
                }
            )
            return base
        return _uncertain(
            "uncertain: ambiguous ball trajectory "
            "(unobserved gap while ball passed rim height)",
            low_conf,
        )

    return _uncertain(
        "uncertain: insufficient valid ball track near hoop "
        "(no observed descent past the rim)",
        min(0.35, hoop_conf * 0.2 + ball_conf * 0.12),
    )


def _hoop_unavailable_text(detail: Optional[str]) -> str:
    """Reason text for attempts that have no usable hoop location."""
    if detail:
        return f"{REASON_NO_VALIDATED_HOOP} ({detail})"
    return "uncertain: hoop unavailable"


def detect_shot_outcomes(
    shot_attempts: pd.DataFrame,
    ball_tracks: pd.DataFrame,
    detections: pd.DataFrame,
    fps: float,
    manual_hoop_box: Optional[Dict[str, float]] = None,
    hoop_detection_method: str = "none",
    ball_detection_method: str = "none",
    pose_df: Optional[pd.DataFrame] = None,
    manual_rim_zone: Optional[Dict[str, float]] = None,
    hoop_unavailable_reason: Optional[str] = None,
) -> pd.DataFrame:
    """
    Estimate made/missed/uncertain outcomes with staged release-linked evidence.

    ``hoop_unavailable_reason`` explains why no hoop could be used (for example
    a rejected automatic rim estimate); it is stored in ``make_miss_reason`` for
    every attempt that has no hoop.
    """
    if shot_attempts.empty:
        return _empty_outcomes_df()

    if hoop_unavailable_reason or (
        ball_detection_method == "none" and hoop_detection_method == "none"
    ):
        rows = []
        for _, row in shot_attempts.iterrows():
            win_start = max(
                0, int(row["start_frame"]) - int(round(PRE_WINDOW_SEC * fps))
            )
            win_end = int(row["end_frame"]) + int(round(POST_WINDOW_SEC * fps))
            r = _base_row(
                int(row["shot_id"]),
                int(row["start_frame"]),
                int(row["peak_frame"]),
                int(row["end_frame"]),
                win_start,
                win_end,
            )
            r["make_miss_reason"] = _hoop_unavailable_text(hoop_unavailable_reason)
            rows.append(r)
        return pd.DataFrame(rows)

    hoop_dets = pd.DataFrame(columns=["frame_index", "confidence", "x1", "y1", "x2", "y2"])
    if not detections.empty and "class_name" in detections.columns:
        hoop_dets = detections[
            detections["class_name"].str.lower().isin(HOOP_LIKE_CLASSES)
        ].copy()

    rows = [
        _evaluate_shot(
            row,
            ball_tracks,
            hoop_dets,
            fps,
            manual_hoop_box,
            hoop_detection_method,
            pose_df=pose_df,
            manual_rim_zone=manual_rim_zone,
            hoop_unavailable_reason=hoop_unavailable_reason,
        )
        for _, row in shot_attempts.iterrows()
    ]
    return pd.DataFrame(rows)


def summarize_outcomes(outcomes: pd.DataFrame) -> Dict[str, Any]:
    if outcomes.empty:
        return {
            "estimated_makes": 0,
            "estimated_misses": 0,
            "uncertain_outcomes": 0,
            "known_outcomes": 0,
            "estimated_fg_percent": None,
        }

    makes = int((outcomes["outcome"] == "made").sum())
    misses = int((outcomes["outcome"] == "missed").sum())
    uncertain = int((outcomes["outcome"] == "uncertain").sum())
    known = makes + misses
    fg = round(100.0 * makes / known, 2) if known > 0 else None

    return {
        "estimated_makes": makes,
        "estimated_misses": misses,
        "uncertain_outcomes": uncertain,
        "known_outcomes": known,
        "estimated_fg_percent": fg,
    }


def save_shot_outcomes(df: pd.DataFrame, output_path: Path) -> Path:
    output_path = Path(output_path)
    if df.empty:
        df = _empty_outcomes_df()
    else:
        for col in OUTCOME_CSV_COLUMNS:
            if col not in df.columns:
                df[col] = np.nan
        df = df[OUTCOME_CSV_COLUMNS]
    df.to_csv(output_path, index=False)
    return output_path
