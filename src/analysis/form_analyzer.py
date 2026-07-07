"""Per-shot form metrics from pose keypoints and grouped shot attempts."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

VISIBILITY_MIN = 0.4
PRE_RELEASE_WINDOW_SEC = 0.5
WRIST_ABOVE_SHOULDER_PX = 5.0
FOLLOW_THROUGH_MAX_SEC = 2.0


def _safe_float(value: Any) -> Optional[float]:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _row_at_frame(pose_df: pd.DataFrame, frame_index: int) -> Optional[pd.Series]:
    matches = pose_df.loc[pose_df["frame_index"] == frame_index]
    if matches.empty:
        return None
    return matches.iloc[0]


def _vis_ok(row: pd.Series, prefix: str) -> bool:
    col = f"{prefix}_vis"
    if col not in row.index:
        return False
    vis = _safe_float(row.get(col))
    return vis is not None and vis >= VISIBILITY_MIN


def _lm_xy(row: pd.Series, prefix: str) -> Optional[tuple[float, float]]:
    if not _vis_ok(row, prefix):
        return None
    x = _safe_float(row.get(f"{prefix}_x"))
    y = _safe_float(row.get(f"{prefix}_y"))
    if x is None or y is None:
        return None
    return x, y


def _knee_bend_category(min_angle: Optional[float]) -> Optional[str]:
    if min_angle is None:
        return None
    if min_angle < 140:
        return "strong loading"
    if min_angle < 160:
        return "moderate loading"
    return "low loading"


def _torso_lean_deg(row: pd.Series) -> Optional[float]:
    ls = _lm_xy(row, "left_shoulder")
    rs = _lm_xy(row, "right_shoulder")
    lh = _lm_xy(row, "left_hip")
    rh = _lm_xy(row, "right_hip")
    if not all([ls, rs, lh, rh]):
        return None
    shoulder_mid = ((ls[0] + rs[0]) / 2, (ls[1] + rs[1]) / 2)
    hip_mid = ((lh[0] + rh[0]) / 2, (lh[1] + rh[1]) / 2)
    dx = shoulder_mid[0] - hip_mid[0]
    dy = shoulder_mid[1] - hip_mid[1]
    if abs(dy) < 1e-6:
        return None
    return float(math.degrees(math.atan2(abs(dx), -dy)))


def _follow_through_sec(
    pose_df: pd.DataFrame,
    release_frame: int,
    side: str,
    fps: float,
    max_frames: int,
) -> Optional[float]:
    if fps <= 0:
        return None
    wrist_key = f"{side}_wrist"
    shoulder_key = f"{side}_shoulder"
    count = 0
    for fi in range(release_frame + 1, release_frame + 1 + max_frames):
        row = _row_at_frame(pose_df, fi)
        if row is None or not int(row.get("detected", 0)):
            break
        wrist = _lm_xy(row, wrist_key)
        shoulder = _lm_xy(row, shoulder_key)
        if wrist is None or shoulder is None:
            break
        if wrist[1] < shoulder[1] - WRIST_ABOVE_SHOULDER_PX:
            count += 1
        else:
            break
    return count / fps if count > 0 else 0.0


def _form_confidence(row: pd.Series, side: str, shot_confidence: float) -> Optional[float]:
    keys = [f"{side}_wrist", f"{side}_shoulder", f"{side}_elbow", "nose"]
    vis_scores: List[float] = []
    for key in keys:
        vis = _safe_float(row.get(f"{key}_vis"))
        if vis is not None:
            vis_scores.append(vis)
    if not vis_scores:
        return None
    visibility_conf = float(np.mean(vis_scores))
    return float(min(1.0, visibility_conf * shot_confidence))


def _feedback_tags(
    wrist_above_shoulder_px: Optional[float],
    release_elbow: Optional[float],
    knee_category: Optional[str],
    drift_x: Optional[float],
    follow_through: Optional[float],
) -> str:
    tags: List[str] = []
    if wrist_above_shoulder_px is not None:
        if wrist_above_shoulder_px >= 30:
            tags.append("high_release")
        elif wrist_above_shoulder_px < 10:
            tags.append("low_release")
    if release_elbow is not None and release_elbow >= 160:
        tags.append("strong_elbow_extension")
    if knee_category == "low loading":
        tags.append("limited_knee_loading")
    if drift_x is not None:
        if drift_x < -20:
            tags.append("body_drift_left")
        elif drift_x > 20:
            tags.append("body_drift_right")
    if follow_through is not None:
        if follow_through >= 0.3:
            tags.append("stable_follow_through")
        elif follow_through < 0.15:
            tags.append("short_follow_through")
    return ",".join(tags)


def _analyze_one_shot(
    pose_df: pd.DataFrame,
    shot_row: pd.Series,
    fps: float,
) -> Dict[str, Any]:
    shot_id = int(shot_row["shot_id"])
    release_frame = int(shot_row["peak_frame"])
    start_frame = int(shot_row["start_frame"])
    end_frame = int(shot_row["end_frame"])
    side = str(shot_row["shooting_side"])
    shot_confidence = _safe_float(shot_row.get("max_confidence")) or 0.0

    release_time = release_frame / fps if fps > 0 else np.nan
    notes: List[str] = []

    release_row = _row_at_frame(pose_df, release_frame)
    if release_row is None or not int(release_row.get("detected", 0)):
        return {
            "shot_id": shot_id,
            "release_frame": release_frame,
            "release_time_sec": release_time,
            "shooting_side": side,
            "release_elbow_angle_deg": np.nan,
            "wrist_height_relative_to_shoulder": np.nan,
            "wrist_height_relative_to_head": np.nan,
            "knee_bend_min_angle_deg": np.nan,
            "knee_bend_category": None,
            "torso_lean_deg": np.nan,
            "body_drift_x_px": np.nan,
            "body_drift_y_px": np.nan,
            "follow_through_duration_sec": np.nan,
            "form_confidence": np.nan,
            "feedback_tags": "",
            "notes": "pose not detected at release frame",
        }

    elbow_col = f"{side}_elbow_angle"
    release_elbow = _safe_float(release_row.get(elbow_col))

    wrist = _lm_xy(release_row, f"{side}_wrist")
    shoulder = _lm_xy(release_row, f"{side}_shoulder")
    nose = _lm_xy(release_row, "nose")

    wrist_above_shoulder_px: Optional[float] = None
    wrist_above_head_px: Optional[float] = None
    if wrist and shoulder:
        wrist_above_shoulder_px = shoulder[1] - wrist[1]
    else:
        notes.append("wrist/shoulder landmarks missing at release")
    if wrist and nose:
        wrist_above_head_px = nose[1] - wrist[1]
    elif wrist:
        notes.append("head landmark missing at release")

    pre_release_frames = max(1, int(round(PRE_RELEASE_WINDOW_SEC * fps)))
    window_start = max(0, release_frame - pre_release_frames)
    window = pose_df.loc[
        (pose_df["frame_index"] >= window_start)
        & (pose_df["frame_index"] < release_frame)
        & (pose_df["detected"] == 1)
    ]
    # Use shooting-side knee; fall back to min of both knees in window.
    knee_angles: List[float] = []
    if not window.empty:
        side_knee = window[f"{side}_knee_angle"].dropna()
        if not side_knee.empty:
            knee_angles.extend(side_knee.astype(float).tolist())
        else:
            for col in ("left_knee_angle", "right_knee_angle"):
                if col in window.columns:
                    vals = window[col].dropna()
                    knee_angles.extend(vals.astype(float).tolist())
    knee_min = float(min(knee_angles)) if knee_angles else None
    knee_category = _knee_bend_category(knee_min)

    torso_lean = _torso_lean_deg(release_row)
    if torso_lean is None:
        notes.append("torso lean unavailable (hip/shoulder landmarks)")

    start_row = _row_at_frame(pose_df, start_frame)
    end_row = _row_at_frame(pose_df, end_frame)
    drift_x: Optional[float] = None
    drift_y: Optional[float] = None
    if start_row is not None and end_row is not None:
        sx = _safe_float(start_row.get("body_center_x"))
        sy = _safe_float(start_row.get("body_center_y"))
        ex = _safe_float(end_row.get("body_center_x"))
        ey = _safe_float(end_row.get("body_center_y"))
        if all(v is not None for v in (sx, sy, ex, ey)):
            drift_x = ex - sx
            drift_y = ey - sy
        else:
            notes.append("body center missing for drift")
    else:
        notes.append("start/end pose missing for drift")

    max_follow_frames = int(round(FOLLOW_THROUGH_MAX_SEC * fps)) if fps > 0 else 0
    follow_through = _follow_through_sec(
        pose_df, release_frame, side, fps, max_follow_frames
    )

    form_conf = _form_confidence(release_row, side, shot_confidence)
    if form_conf is not None and form_conf < 0.4:
        notes.append("low landmark visibility at release")

    tags = _feedback_tags(
        wrist_above_shoulder_px,
        release_elbow,
        knee_category,
        drift_x,
        follow_through,
    )

    return {
        "shot_id": shot_id,
        "release_frame": release_frame,
        "release_time_sec": (
            round(release_time, 3)
            if release_time is not None and np.isfinite(release_time)
            else np.nan
        ),
        "shooting_side": side,
        "release_elbow_angle_deg": release_elbow if release_elbow is not None else np.nan,
        "wrist_height_relative_to_shoulder": (
            round(wrist_above_shoulder_px, 2)
            if wrist_above_shoulder_px is not None
            else np.nan
        ),
        "wrist_height_relative_to_head": (
            round(wrist_above_head_px, 2) if wrist_above_head_px is not None else np.nan
        ),
        "knee_bend_min_angle_deg": knee_min if knee_min is not None else np.nan,
        "knee_bend_category": knee_category,
        "torso_lean_deg": round(torso_lean, 2) if torso_lean is not None else np.nan,
        "body_drift_x_px": round(drift_x, 2) if drift_x is not None else np.nan,
        "body_drift_y_px": round(drift_y, 2) if drift_y is not None else np.nan,
        "follow_through_duration_sec": (
            round(follow_through, 3) if follow_through is not None else np.nan
        ),
        "form_confidence": round(form_conf, 4) if form_conf is not None else np.nan,
        "feedback_tags": tags,
        "notes": "; ".join(notes) if notes else "pose-based heuristic form proxy",
    }


def analyze_shot_form(
    pose_keypoints: pd.DataFrame,
    shot_attempts: pd.DataFrame,
    fps: float,
) -> pd.DataFrame:
    """
    Compute per-shot form metrics for each grouped estimated shot attempt.

    Returns a DataFrame suitable for export as shot_form_metrics.csv.
    """
    if shot_attempts.empty:
        return pd.DataFrame(
            columns=[
                "shot_id",
                "release_frame",
                "release_time_sec",
                "shooting_side",
                "release_elbow_angle_deg",
                "wrist_height_relative_to_shoulder",
                "wrist_height_relative_to_head",
                "knee_bend_min_angle_deg",
                "knee_bend_category",
                "torso_lean_deg",
                "body_drift_x_px",
                "body_drift_y_px",
                "follow_through_duration_sec",
                "form_confidence",
                "feedback_tags",
                "notes",
            ]
        )

    rows = [
        _analyze_one_shot(pose_keypoints, shot_row, fps)
        for _, shot_row in shot_attempts.iterrows()
    ]
    return pd.DataFrame(rows)


def summarize_form_metrics(form_df: pd.DataFrame) -> Dict[str, Any]:
    """Aggregate form metrics for dashboard cards and report summary."""
    if form_df.empty:
        return {
            "shots_analyzed": 0,
            "avg_form_confidence": None,
            "high_release_count": 0,
            "limited_knee_loading_count": 0,
            "avg_follow_through_sec": None,
        }

    conf = form_df["form_confidence"].dropna()
    follow = form_df["follow_through_duration_sec"].dropna()

    def _tag_count(tag: str) -> int:
        if "feedback_tags" not in form_df.columns:
            return 0
        return int(
            form_df["feedback_tags"]
            .fillna("")
            .str.contains(tag, regex=False)
            .sum()
        )

    return {
        "shots_analyzed": len(form_df),
        "avg_form_confidence": round(float(conf.mean()), 3) if not conf.empty else None,
        "high_release_count": _tag_count("high_release"),
        "limited_knee_loading_count": _tag_count("limited_knee_loading"),
        "avg_follow_through_sec": (
            round(float(follow.mean()), 3) if not follow.empty else None
        ),
    }
