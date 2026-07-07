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


def _valid_ball_tracks(ball_tracks: pd.DataFrame) -> pd.DataFrame:
    if ball_tracks.empty:
        return ball_tracks
    if "track_valid" in ball_tracks.columns:
        return ball_tracks[ball_tracks["track_valid"] == 1].copy()
    return ball_tracks.copy()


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


def _has_rejected_jump_near(
    ball_tracks: pd.DataFrame,
    frame_index: int,
    window: int = RIM_JUMP_WINDOW,
) -> bool:
    if ball_tracks.empty or "rejected_jump" not in ball_tracks.columns:
        return False
    nearby = ball_tracks[
        (ball_tracks["frame_index"] >= frame_index - window)
        & (ball_tracks["frame_index"] <= frame_index + window)
    ]
    return bool((nearby["rejected_jump"] == 1).any())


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
    rim_zone: Dict[str, float],
    first_cross_frame: int,
) -> bool:
    """Ball should approach the rim from above, not spawn inside the zone."""
    before = post_release[post_release["frame_index"] < first_cross_frame]
    if before.empty:
        return False
    for _, row in before.iterrows():
        if _is_interpolated(row):
            continue
        if float(row["cy"]) < rim_zone["y1"] - 8.0:
            return True
    return False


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
                base["make_miss_reason"] = "uncertain: hoop unavailable"
                return base

    rim_zone = resolve_rim_scoring_zone(hoop_box, manual_rim_zone)
    if rim_zone is None:
        base["make_miss_reason"] = "uncertain: hoop unavailable"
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

    valid_tracks = _valid_ball_tracks(ball_tracks)
    window_ball = valid_tracks[
        (valid_tracks["frame_index"] >= win_start)
        & (valid_tracks["frame_index"] <= win_end)
    ]
    post_release = window_ball[window_ball["frame_index"] >= release_frame].sort_values(
        "frame_index"
    )

    release_pt = _release_point(pose_df, release_frame, shooting_side)
    link = analyze_release_linkage(
        window_ball, release_frame, release_pt, rim_zone, hoop_box
    )
    _apply_link_fields(base, link)

    valid_near_hoop, non_interp_near_hoop = _count_hoop_points(post_release, rim_zone)
    base["valid_points_near_hoop"] = valid_near_hoop
    base["non_interpolated_points_near_hoop"] = non_interp_near_hoop

    # Stage 1: post-release ball detections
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
        if link.method == "hoop_only_unlinked":
            base["make_miss_reason"] = "uncertain: ball track not linked to release"
        else:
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

    non_interp_in_rim: List[int] = []
    interp_in_rim: List[int] = []
    downward_non_interp = False
    below_rim_non_interp = False
    entered_rim_non_interp = False
    approached = non_interp_near_hoop >= MIN_NON_INTERP_NEAR_HOOP

    # Stage 4–5: rim crossing evidence (non-interpolated only for outcomes)
    for _, brow in post_release.iterrows():
        fi = int(brow["frame_index"])
        cx, cy = float(brow["cx"]), float(brow["cy"])
        interp = _is_interpolated(brow)
        crosses = ball_crosses_scoring_zone(cx, cy, rim_zone, RIM_ZONE_TOLERANCE_PX)
        if crosses:
            if interp:
                interp_in_rim.append(fi)
            else:
                non_interp_in_rim.append(fi)
                entered_rim_non_interp = True
                vy = as_float(brow.get("vertical_velocity_px_per_frame"))
                if vy is not None and vy >= MIN_DOWNWARD_VY:
                    downward_non_interp = True
        elif not interp and entered_rim_non_interp and cy > rim_bottom + below_margin:
            below_rim_non_interp = True

    used_interp = len(interp_in_rim) > 0 and len(non_interp_in_rim) == 0
    if non_interp_in_rim and interp_in_rim:
        total_rim = len(non_interp_in_rim) + len(interp_in_rim)
        used_interp = len(interp_in_rim) / total_rim > MAX_INTERP_RATIO_FOR_OUTCOME
    base["used_interpolation_for_outcome"] = int(used_interp)

    if used_interp:
        base["make_miss_reason"] = "uncertain: ambiguous ball trajectory"
        base["outcome_confidence"] = round(min(0.32, hoop_conf * 0.15 + ball_conf * 0.1), 4)
        return base

    rim_cross_frame: Optional[int] = non_interp_in_rim[0] if non_interp_in_rim else None
    if rim_cross_frame is not None and _has_rejected_jump_near(ball_tracks, rim_cross_frame):
        base["make_miss_reason"] = "uncertain: ambiguous ball trajectory"
        base["outcome_confidence"] = round(min(0.32, hoop_conf * 0.15), 4)
        return base

    # Stage 4: made — consecutive non-interp rim crossings from above
    consecutive_in_rim = _max_consecutive(non_interp_in_rim)
    entered_from_above = (
        _entered_rim_from_above(post_release, rim_zone, non_interp_in_rim[0])
        if non_interp_in_rim
        else False
    )
    if not entered_from_above and link.method in ("near_release", "trajectory_corridor"):
        entered_from_above = True
    if (
        consecutive_in_rim >= MIN_CONSECUTIVE_IN_RIM
        and downward_non_interp
        and below_rim_non_interp
        and entered_from_above
        and (
            link.method == "near_release"
            or (
                link.method == "trajectory_corridor"
                and consecutive_in_rim >= 3
            )
        )
    ):
        conf = min(0.82, 0.4 + hoop_conf * 0.2 + ball_conf * 0.2)
        base.update(
            {
                "outcome": "made",
                "outcome_confidence": round(conf, 4),
                "outcome_frame": non_interp_in_rim[0],
                "make_miss_reason": (
                    "made: ball entered scoring zone with downward motion and "
                    "continued below rim"
                ),
            }
        )
        return base

    # Stage 5: missed — approached rim but no scoring-zone pass
    if approached and not non_interp_in_rim and non_interp_near_hoop >= MIN_NON_INTERP_NEAR_HOOP:
        miss_frame = int(post_release.iloc[-1]["frame_index"])
        if _has_rejected_jump_near(ball_tracks, miss_frame):
            base["make_miss_reason"] = "uncertain: ambiguous ball trajectory"
            base["outcome_confidence"] = round(min(0.32, hoop_conf * 0.15), 4)
            return base
        conf = min(0.62, 0.32 + hoop_conf * 0.15 + ball_conf * 0.12)
        base.update(
            {
                "outcome": "missed",
                "outcome_confidence": round(conf, 4),
                "outcome_frame": miss_frame,
                "make_miss_reason": (
                    "missed: ball approached hoop but exited scoring region"
                ),
            }
        )
        return base

    base["make_miss_reason"] = "uncertain: ambiguous ball trajectory"
    base["outcome_confidence"] = round(min(0.35, hoop_conf * 0.2 + ball_conf * 0.12), 4)
    return base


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
) -> pd.DataFrame:
    """Estimate made/missed/uncertain outcomes with staged release-linked evidence."""
    if shot_attempts.empty:
        return _empty_outcomes_df()

    if ball_detection_method == "none" and hoop_detection_method == "none":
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
            r["make_miss_reason"] = "uncertain: hoop unavailable"
            rows.append(r)
        return pd.DataFrame(rows)

    hoop_dets = pd.DataFrame()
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
