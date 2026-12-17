"""Per-shot form metrics from pose keypoints and grouped shot attempts."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from src.analysis.body_scale import BASIS_PX_FALLBACK, MIN_TORSO_PX, scale_px

VISIBILITY_MIN = 0.4
PRE_RELEASE_WINDOW_SEC = 0.5
# Pixel thresholds below are values at REFERENCE_TORSO_PX (see body_scale) and
# scale with the shooter's torso length; they apply unscaled only when no torso
# length is available, and each row records which basis was used.
WRIST_ABOVE_SHOULDER_PX = 5.0
DRIFT_TAG_PX = 20.0
HIGH_RELEASE_PX = 30.0
LOW_RELEASE_PX = 10.0
FOLLOW_THROUGH_MAX_SEC = 2.0
MIN_TORSO_SAMPLES = 3

# Release is the pose-proxy peak frame, not a ball-release observation.
RELEASE_METHOD_POSE_PROXY = "pose_proxy"

FOLLOW_THROUGH_OBSERVED_END = "observed_end"
FOLLOW_THROUGH_WINDOW_LIMIT = "reached_window_limit"
FOLLOW_THROUGH_LOWER_BOUND = "pose_lost_lower_bound"
FOLLOW_THROUGH_MISSING_AFTER_RELEASE = "pose_missing_after_release"
FOLLOW_THROUGH_MISSING_AT_RELEASE = "pose_missing_at_release"
FOLLOW_THROUGH_NO_FPS = "fps_unavailable"

BASIS_NOT_EVALUATED = "not_evaluated"

# Tags that no evidence supports as per-shot coaching (research 03 section 6.3):
# non-discriminative angle cut-offs, raw-pixel-scale release height, knee
# "loading" categories (the legacy knee column is thigh inclination), and
# follow-through duration. They stay in ``descriptive_tags`` for the record only.
DESCRIPTIVE_TAGS = (
    "high_release",
    "low_release",
    "strong_elbow_extension",
    "limited_knee_loading",
    "stable_follow_through",
    "short_follow_through",
)
FORM_TAG_NOTE = (
    "high_release_count and limited_knee_loading_count are descriptive counts of "
    "non-coaching tags (descriptive_tags column); they are not coaching advice. "
    "feedback_tags holds only body-drift tags."
)

FORM_COLUMNS = [
    "shot_id",
    "release_frame",
    "release_time_sec",
    "shooting_side",
    "release_method",
    "release_elbow_angle_deg",
    "wrist_height_relative_to_shoulder",
    "wrist_height_relative_to_head",
    "wrist_height_relative_to_shoulder_torso",
    "wrist_height_relative_to_head_torso",
    "knee_flexion_min_deg",
    # Legacy column: the value is thigh inclination against vertical, NOT knee
    # flexion. Kept populated for compatibility; prefer knee_flexion_min_deg.
    "knee_bend_min_angle_deg",
    "thigh_inclination_min_deg",
    "knee_bend_category",
    "torso_lean_deg",
    "body_drift_x_px",
    "body_drift_y_px",
    "body_drift_x_torso",
    "body_drift_y_torso",
    "torso_length_px",
    "threshold_basis",
    "follow_through_duration_sec",
    "follow_through_status",
    "form_confidence",
    "feedback_tags",
    "descriptive_tags",
    "notes",
]


def _safe_float(value: Any) -> Optional[float]:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _nan_if_none(value: Optional[float], ndigits: Optional[int] = None) -> float:
    if value is None:
        return np.nan
    return round(value, ndigits) if ndigits is not None else value


def _row_at_frame(pose_df: pd.DataFrame, frame_index: int) -> Optional[pd.Series]:
    matches = pose_df.loc[pose_df["frame_index"] == frame_index]
    if matches.empty:
        return None
    return matches.iloc[0]


def _is_detected(row: Optional[pd.Series]) -> bool:
    if row is None:
        return False
    detected = _safe_float(row.get("detected", 0))
    return detected is not None and int(detected) == 1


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
    """Deprecated descriptive category over the legacy thigh-inclination value."""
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


def _torso_length_px(
    pose_df: pd.DataFrame, start_frame: int, end_frame: int
) -> Optional[float]:
    """Median shoulder-mid to hip-mid distance over detected frames in the window."""
    names = ("left_shoulder", "right_shoulder", "left_hip", "right_hip")
    cols = [f"{n}_{s}" for n in names for s in ("x", "y", "vis")]
    if any(c not in pose_df.columns for c in cols):
        return None
    in_window = (
        (pose_df["frame_index"] >= start_frame)
        & (pose_df["frame_index"] <= end_frame)
        & (pose_df["detected"] == 1)
    )
    w = pose_df.loc[in_window, cols].apply(pd.to_numeric, errors="coerce")
    vis_ok = (w[[f"{n}_vis" for n in names]] >= VISIBILITY_MIN).all(axis=1)
    w = w[vis_ok].dropna()
    if len(w) < MIN_TORSO_SAMPLES:
        return None
    sx = (w["left_shoulder_x"] + w["right_shoulder_x"]) / 2.0
    sy = (w["left_shoulder_y"] + w["right_shoulder_y"]) / 2.0
    hx = (w["left_hip_x"] + w["right_hip_x"]) / 2.0
    hy = (w["left_hip_y"] + w["right_hip_y"]) / 2.0
    length = float(np.median(np.hypot(sx - hx, sy - hy)))
    if not math.isfinite(length) or length < MIN_TORSO_PX:
        return None
    return length


def _follow_through(
    pose_df: pd.DataFrame,
    release_frame: int,
    side: str,
    fps: float,
    max_frames: int,
    margin_px: float,
) -> Tuple[Optional[float], str]:
    """Seconds the shooting wrist stays above the shoulder after release, plus a status.

    Returns ``(None, ...)`` when the first post-release frame has no usable
    pose or wrist/shoulder landmarks: that is unknown, not 0.0. ``0.0`` means
    the wrist was observed and already at or below the threshold. A duration cut
    short by lost pose is a lower bound, not a measured end.
    """
    if fps <= 0:
        return None, FOLLOW_THROUGH_NO_FPS
    wrist_key = f"{side}_wrist"
    shoulder_key = f"{side}_shoulder"
    count = 0
    status = FOLLOW_THROUGH_WINDOW_LIMIT
    for offset, fi in enumerate(range(release_frame + 1, release_frame + 1 + max_frames)):
        row = _row_at_frame(pose_df, fi)
        wrist = shoulder = None
        if _is_detected(row):
            wrist = _lm_xy(row, wrist_key)
            shoulder = _lm_xy(row, shoulder_key)
        if wrist is None or shoulder is None:
            if offset == 0:
                return None, FOLLOW_THROUGH_MISSING_AFTER_RELEASE
            status = FOLLOW_THROUGH_LOWER_BOUND
            break
        if wrist[1] < shoulder[1] - margin_px:
            count += 1
        else:
            status = FOLLOW_THROUGH_OBSERVED_END
            break
    return count / fps, status


def _form_confidence(
    row: pd.Series, side: str, shot_confidence: Optional[float]
) -> Optional[float]:
    if shot_confidence is None:
        return None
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
    torso_px: Optional[float] = None,
) -> Tuple[str, str]:
    """Return ``(feedback_tags, descriptive_tags)`` as comma-joined strings.

    ``feedback_tags`` keeps only the body-drift tags. The tags listed in
    ``DESCRIPTIVE_TAGS`` are computed exactly as before but reported separately.
    """
    drift_px, _ = scale_px(DRIFT_TAG_PX, torso_px)
    high_px, _ = scale_px(HIGH_RELEASE_PX, torso_px)
    low_px, _ = scale_px(LOW_RELEASE_PX, torso_px)

    coaching: List[str] = []
    if drift_x is not None:
        if drift_x < -drift_px:
            coaching.append("body_drift_left")
        elif drift_x > drift_px:
            coaching.append("body_drift_right")

    descriptive: List[str] = []
    if wrist_above_shoulder_px is not None:
        if wrist_above_shoulder_px >= high_px:
            descriptive.append("high_release")
        elif wrist_above_shoulder_px < low_px:
            descriptive.append("low_release")
    if release_elbow is not None and release_elbow >= 160:
        descriptive.append("strong_elbow_extension")
    if knee_category == "low loading":
        descriptive.append("limited_knee_loading")
    if follow_through is not None:
        if follow_through >= 0.3:
            descriptive.append("stable_follow_through")
        elif follow_through < 0.15:
            descriptive.append("short_follow_through")
    return ",".join(coaching), ",".join(descriptive)


def _knee_min(window: pd.DataFrame, side: str, suffix: str) -> Optional[float]:
    """Minimum of the shooting-side knee series, else of both knees (existing fallback)."""
    angles: List[float] = []
    side_col = f"{side}_{suffix}"
    side_vals = window[side_col].dropna() if side_col in window.columns else None
    if side_vals is not None and not side_vals.empty:
        angles.extend(side_vals.astype(float).tolist())
    else:
        for col in (f"left_{suffix}", f"right_{suffix}"):
            if col in window.columns:
                angles.extend(window[col].dropna().astype(float).tolist())
    return float(min(angles)) if angles else None


def _empty_row(
    shot_id: int, release_frame: int, release_time: float, side: str, note: str, status: str
) -> Dict[str, Any]:
    row: Dict[str, Any] = {c: np.nan for c in FORM_COLUMNS}
    row.update(
        {
            "shot_id": shot_id,
            "release_frame": release_frame,
            "release_time_sec": release_time,
            "shooting_side": side,
            "release_method": RELEASE_METHOD_POSE_PROXY,
            "knee_bend_category": None,
            "threshold_basis": BASIS_NOT_EVALUATED,
            "follow_through_status": status,
            "feedback_tags": "",
            "descriptive_tags": "",
            "notes": note,
        }
    )
    return row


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
    shot_confidence = _safe_float(shot_row.get("max_confidence"))

    release_time = release_frame / fps if fps > 0 else np.nan
    notes: List[str] = []

    release_row = _row_at_frame(pose_df, release_frame)
    if not _is_detected(release_row):
        return _empty_row(
            shot_id,
            release_frame,
            release_time,
            side,
            "pose not detected at release frame",
            FOLLOW_THROUGH_MISSING_AT_RELEASE,
        )

    elbow_col = f"{side}_elbow_angle"
    release_elbow = _safe_float(release_row.get(elbow_col))

    wrist = _lm_xy(release_row, f"{side}_wrist")
    shoulder = _lm_xy(release_row, f"{side}_shoulder")
    nose = _lm_xy(release_row, "nose")

    pre_release_frames = max(1, int(round(PRE_RELEASE_WINDOW_SEC * fps)))
    window_start = max(0, release_frame - pre_release_frames)

    # Body scale for every pixel threshold in this shot.
    torso_px = _torso_length_px(pose_df, window_start, release_frame)
    _, threshold_basis = scale_px(1.0, torso_px)
    if threshold_basis == BASIS_PX_FALLBACK:
        notes.append("torso length unavailable; pixel thresholds used unscaled")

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

    window = pose_df.loc[
        (pose_df["frame_index"] >= window_start)
        & (pose_df["frame_index"] < release_frame)
        & (pose_df["detected"] == 1)
    ]
    knee_min: Optional[float] = None  # legacy thigh inclination
    knee_flexion_min: Optional[float] = None
    if not window.empty:
        knee_min = _knee_min(window, side, "knee_angle")
        knee_flexion_min = _knee_min(window, side, "knee_flexion_deg")
    knee_category = _knee_bend_category(knee_min)
    if knee_flexion_min is None:
        notes.append("knee flexion unavailable (ankle not visible in pre-release window)")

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
    follow_margin_px, _ = scale_px(WRIST_ABOVE_SHOULDER_PX, torso_px)
    follow_through, follow_status = _follow_through(
        pose_df, release_frame, side, fps, max_follow_frames, follow_margin_px
    )
    if follow_through is None:
        notes.append(f"follow-through unknown ({follow_status})")

    form_conf = _form_confidence(release_row, side, shot_confidence)
    if form_conf is not None and form_conf < 0.4:
        notes.append("low landmark visibility at release")

    feedback_tags, descriptive_tags = _feedback_tags(
        wrist_above_shoulder_px,
        release_elbow,
        knee_category,
        drift_x,
        follow_through,
        torso_px,
    )

    def _per_torso(value: Optional[float]) -> float:
        if value is None or torso_px is None:
            return np.nan
        return round(value / torso_px, 4)

    return {
        "shot_id": shot_id,
        "release_frame": release_frame,
        "release_time_sec": (
            round(release_time, 3)
            if release_time is not None and np.isfinite(release_time)
            else np.nan
        ),
        "shooting_side": side,
        "release_method": RELEASE_METHOD_POSE_PROXY,
        "release_elbow_angle_deg": release_elbow if release_elbow is not None else np.nan,
        "wrist_height_relative_to_shoulder": _nan_if_none(wrist_above_shoulder_px, 2),
        "wrist_height_relative_to_head": _nan_if_none(wrist_above_head_px, 2),
        "wrist_height_relative_to_shoulder_torso": _per_torso(wrist_above_shoulder_px),
        "wrist_height_relative_to_head_torso": _per_torso(wrist_above_head_px),
        "knee_flexion_min_deg": _nan_if_none(knee_flexion_min),
        "knee_bend_min_angle_deg": _nan_if_none(knee_min),
        "thigh_inclination_min_deg": _nan_if_none(knee_min),
        "knee_bend_category": knee_category,
        "torso_lean_deg": _nan_if_none(torso_lean, 2),
        "body_drift_x_px": _nan_if_none(drift_x, 2),
        "body_drift_y_px": _nan_if_none(drift_y, 2),
        "body_drift_x_torso": _per_torso(drift_x),
        "body_drift_y_torso": _per_torso(drift_y),
        "torso_length_px": _nan_if_none(torso_px, 2),
        "threshold_basis": threshold_basis,
        "follow_through_duration_sec": _nan_if_none(follow_through, 3),
        "follow_through_status": follow_status,
        "form_confidence": _nan_if_none(form_conf, 4),
        "feedback_tags": feedback_tags,
        "descriptive_tags": descriptive_tags,
        "notes": "; ".join(notes) if notes else "pose-based heuristic form proxy",
    }


def analyze_shot_form(
    pose_keypoints: pd.DataFrame,
    shot_attempts: pd.DataFrame,
    fps: float,
) -> pd.DataFrame:
    """
    Compute per-shot form metrics for each grouped estimated shot attempt.

    Returns a DataFrame suitable for export as shot_form_metrics.csv. Values
    that could not be measured are NaN, never 0.
    """
    if shot_attempts.empty:
        return pd.DataFrame(columns=FORM_COLUMNS)

    rows = [
        _analyze_one_shot(pose_keypoints, shot_row, fps)
        for _, shot_row in shot_attempts.iterrows()
    ]
    return pd.DataFrame(rows, columns=FORM_COLUMNS)


def summarize_form_metrics(form_df: pd.DataFrame) -> Dict[str, Any]:
    """Aggregate form metrics for dashboard cards and report summary."""
    if form_df.empty:
        return {
            "shots_analyzed": 0,
            "avg_form_confidence": None,
            "high_release_count": 0,
            "limited_knee_loading_count": 0,
            "avg_follow_through_sec": None,
            "form_tag_note": FORM_TAG_NOTE,
        }

    conf = form_df["form_confidence"].dropna()
    follow = form_df["follow_through_duration_sec"].dropna()
    # Frames written before descriptive_tags existed carried these tags in feedback_tags.
    tag_col = "descriptive_tags" if "descriptive_tags" in form_df.columns else "feedback_tags"

    def _tag_count(tag: str) -> int:
        if tag_col not in form_df.columns:
            return 0
        return int(form_df[tag_col].fillna("").str.contains(tag, regex=False).sum())

    return {
        "shots_analyzed": len(form_df),
        "avg_form_confidence": round(float(conf.mean()), 3) if not conf.empty else None,
        "high_release_count": _tag_count("high_release"),
        "limited_knee_loading_count": _tag_count("limited_knee_loading"),
        "avg_follow_through_sec": (
            round(float(follow.mean()), 3) if not follow.empty else None
        ),
        "form_tag_note": FORM_TAG_NOTE,
    }
