"""Track basketball from per-frame ball detections."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from src.utils.scalars import is_finite_number

BALL_CLASSES = {"ball", "basketball", "sports ball", "sport ball"}
DEFAULT_MAX_GAP_FRAMES = 3
MAX_ALLOWED_GAP_FRAMES = 5
DEFAULT_MAX_SPEED_MULT = 1.35

TRACK_CSV_COLUMNS = [
    "frame_index",
    "time_sec",
    "cx",
    "cy",
    "confidence",
    "dx",
    "dy",
    "speed_px_per_frame",
    "vertical_velocity_px_per_frame",
    "interpolated",
    "track_valid",
    "rejected_jump",
    "source_detection_confidence",
    "smoothed_confidence",
]


def _empty_tracks_df() -> pd.DataFrame:
    return pd.DataFrame(columns=TRACK_CSV_COLUMNS)


def _max_jump_px(fps: float, frame_w: int, frame_h: int, gap: int = 1) -> float:
    """Max plausible ball displacement per frame gap from FPS and frame size."""
    ref = float(min(frame_w, frame_h))
    max_speed = ref * DEFAULT_MAX_SPEED_MULT
    per_frame = max_speed / max(fps, 1.0)
    return per_frame * max(gap, 1)


def _spatially_plausible(
    cx: float,
    cy: float,
    prev_cx: float,
    prev_cy: float,
    gap: int,
    fps: float,
    frame_w: int,
    frame_h: int,
) -> bool:
    dist = float(np.hypot(cx - prev_cx, cy - prev_cy))
    return dist <= _max_jump_px(fps, frame_w, frame_h, gap)


def summarize_ball_tracks(tracks: pd.DataFrame) -> Dict[str, Any]:
    """
    Aggregate ball track quality stats for metrics/reporting.

    Each count is the number of ``ball_tracks.csv`` rows with the matching
    flag, so the summary reconciles with the saved rows:

    - ``valid_ball_track_points``: rows with ``track_valid == 1`` (observed,
      accepted detections).
    - ``interpolated_ball_track_points``: rows with ``interpolated == 1``
      (gap-filled positions; never observed).
    - ``rejected_ball_jumps``: rows with ``rejected_jump == 1`` (frames whose
      observed detection was rejected as a physically implausible jump).
    """
    if tracks.empty:
        rejected = 0
        if hasattr(tracks, "attrs"):
            rejected = int(tracks.attrs.get("rejected_ball_jumps", 0))
        return {
            "valid_ball_track_points": 0,
            "rejected_ball_jumps": rejected,
            "interpolated_ball_track_points": 0,
        }
    valid = tracks[tracks.get("track_valid", 1) == 1] if "track_valid" in tracks.columns else tracks
    rejected = int(tracks.attrs.get("rejected_ball_jumps", 0)) if hasattr(tracks, "attrs") else 0
    if "rejected_jump" in tracks.columns:
        rejected = max(rejected, int(tracks["rejected_jump"].sum()))
    interp = int(tracks["interpolated"].sum()) if "interpolated" in tracks.columns else 0
    detected = valid[valid.get("interpolated", 0) == 0] if "interpolated" in valid.columns else valid
    return {
        "valid_ball_track_points": int(len(detected)),
        "rejected_ball_jumps": rejected,
        "interpolated_ball_track_points": interp,
    }


def track_ball(
    detections: pd.DataFrame,
    fps: float,
    max_gap_frames: int = DEFAULT_MAX_GAP_FRAMES,
    frame_size: Optional[Tuple[int, int]] = None,
) -> pd.DataFrame:
    """
    Build a ball track from ball_hoop_detections.csv ball rows.

    Keeps highest-confidence ball per frame, fills short gaps (default <=3 frames)
    only when spatially plausible, and rejects impossible jumps.

    Row semantics (one row per frame):

    - observed: ``track_valid=1, interpolated=0, rejected_jump=0``
    - interpolated: ``track_valid=0, interpolated=1`` (``rejected_jump=1`` when
      the frame also had a detection that was rejected)
    - rejected only: ``track_valid=0, interpolated=0, rejected_jump=1``; cx/cy
      are the rejected detection's position, kept as raw evidence
    """
    max_gap_frames = min(max(1, max_gap_frames), MAX_ALLOWED_GAP_FRAMES)
    if detections.empty or "class_name" not in detections.columns:
        return _empty_tracks_df()

    balls = detections[
        detections["class_name"].str.lower().isin(BALL_CLASSES)
    ].copy()
    if balls.empty:
        return _empty_tracks_df()

    frame_w, frame_h = frame_size if frame_size else (1280, 720)

    balls = balls.sort_values(["frame_index", "confidence"], ascending=[True, False])
    per_frame = balls.groupby("frame_index", as_index=False).first()
    known: Dict[int, Dict[str, Any]] = {
        int(row["frame_index"]): row.to_dict() for _, row in per_frame.iterrows()
    }
    frame_list = sorted(known.keys())
    if not frame_list:
        return _empty_tracks_df()

    accepted: Dict[int, Dict[str, Any]] = {}
    rejected: Dict[int, Dict[str, Any]] = {}
    last_fi: Optional[int] = None
    last_cx: Optional[float] = None
    last_cy: Optional[float] = None

    for fi in frame_list:
        row = known[fi]
        cx, cy = float(row["cx"]), float(row["cy"])
        src_conf = float(row.get("confidence", 0))
        if last_fi is not None:
            gap = fi - last_fi
            if gap > 0 and not _spatially_plausible(
                cx, cy, last_cx, last_cy, gap, fps, frame_w, frame_h
            ):
                rejected[fi] = row
                continue
        accepted[fi] = {
            **row,
            "_source_confidence": src_conf,
            "_rejected_jump": 0,
        }
        last_fi, last_cx, last_cy = fi, cx, cy

    if not accepted:
        return _empty_tracks_df()

    filled: Dict[int, Dict[str, Any]] = dict(accepted)
    sorted_accepted = sorted(accepted.keys())

    for i in range(len(sorted_accepted) - 1):
        gap_start = sorted_accepted[i]
        gap_end = sorted_accepted[i + 1]
        gap_len = gap_end - gap_start
        if gap_len <= 1 or gap_len - 1 > max_gap_frames:
            continue
        srow, erow = filled[gap_start], filled[gap_end]
        scx, scy = float(srow["cx"]), float(srow["cy"])
        ecx, ecy = float(erow["cx"]), float(erow["cy"])
        if not _spatially_plausible(ecx, ecy, scx, scy, gap_len, fps, frame_w, frame_h):
            continue
        for gfi in range(gap_start + 1, gap_end):
            t = (gfi - gap_start) / gap_len
            icx = scx + t * (ecx - scx)
            icy = scy + t * (ecy - scy)
            filled[gfi] = {
                "frame_index": gfi,
                "cx": icx,
                "cy": icy,
                "confidence": (
                    float(srow.get("_source_confidence", 0)) * (1 - t)
                    + float(erow.get("_source_confidence", 0)) * t
                ),
                "_source_confidence": (
                    float(srow.get("_source_confidence", 0)) * (1 - t)
                    + float(erow.get("_source_confidence", 0)) * t
                ),
                "_interpolated": True,
                "_rejected_jump": 0,
            }

    # Record every rejected detection on its own frame so the row flags
    # reconcile with the summary count. If the frame was gap-filled the row
    # keeps the interpolated position; otherwise it keeps the rejected
    # detection's position as raw evidence. Either way it is never track_valid.
    for rfi, rrow in rejected.items():
        if rfi in filled:
            filled[rfi]["_rejected_jump"] = 1
        else:
            rconf = float(rrow.get("confidence", 0))
            filled[rfi] = {
                **rrow,
                "_source_confidence": rconf,
                "_rejected_jump": 1,
                "_rejected_only": True,
            }

    track_rows: List[Dict[str, Any]] = []
    prev: Optional[Dict[str, Any]] = None
    conf_window: List[float] = []

    for fi in sorted(filled.keys()):
        row = filled[fi]
        cx, cy = float(row["cx"]), float(row["cy"])
        time_sec = fi / fps if fps > 0 else 0.0
        src_conf = float(row.get("_source_confidence", row.get("confidence", 0)))
        interpolated = bool(row.get("_interpolated", False))
        rejected_only = bool(row.get("_rejected_only", False))

        dx = dy = np.nan
        speed = np.nan
        v_vel = np.nan
        if rejected_only:
            # Not part of the track: no motion values, no effect on smoothing
            # or on the motion of later points.
            track_rows.append(
                {
                    "frame_index": fi,
                    "time_sec": round(time_sec, 3),
                    "cx": round(cx, 2),
                    "cy": round(cy, 2),
                    "confidence": round(src_conf, 4),
                    "dx": np.nan,
                    "dy": np.nan,
                    "speed_px_per_frame": np.nan,
                    "vertical_velocity_px_per_frame": np.nan,
                    "interpolated": 0,
                    "track_valid": 0,
                    "rejected_jump": 1,
                    "source_detection_confidence": round(src_conf, 4),
                    "smoothed_confidence": np.nan,
                }
            )
            continue
        if prev is not None:
            dfi = fi - int(prev["frame_index"])
            if dfi > 0:
                dx = cx - float(prev["cx"])
                dy = cy - float(prev["cy"])
                speed = float(np.hypot(dx, dy) / dfi)
                v_vel = float(dy / dfi)

        conf_window.append(src_conf)
        if len(conf_window) > 5:
            conf_window.pop(0)
        smoothed = float(np.mean(conf_window))

        track_valid = 1
        if interpolated:
            track_valid = 0

        track_rows.append(
            {
                "frame_index": fi,
                "time_sec": round(time_sec, 3),
                "cx": round(cx, 2),
                "cy": round(cy, 2),
                "confidence": round(float(row.get("confidence", src_conf)), 4),
                "dx": round(dx, 2) if is_finite_number(dx) else np.nan,
                "dy": round(dy, 2) if is_finite_number(dy) else np.nan,
                "speed_px_per_frame": round(speed, 2) if is_finite_number(speed) else np.nan,
                "vertical_velocity_px_per_frame": (
                    round(v_vel, 2) if is_finite_number(v_vel) else np.nan
                ),
                "interpolated": int(interpolated),
                "track_valid": track_valid,
                "rejected_jump": int(row.get("_rejected_jump", 0)),
                "source_detection_confidence": round(src_conf, 4),
                "smoothed_confidence": round(smoothed, 4),
            }
        )
        prev = {"frame_index": fi, "cx": cx, "cy": cy}

    df = pd.DataFrame(track_rows)
    if rejected and not df.empty:
        df.attrs["rejected_ball_jumps"] = len(rejected)
    return df


def save_ball_tracks(df: pd.DataFrame, output_path: Path) -> Path:
    """Save ball_tracks.csv; empty with headers if no tracks."""
    output_path = Path(output_path)
    if df.empty:
        df = _empty_tracks_df()
    df.to_csv(output_path, index=False)
    return output_path
