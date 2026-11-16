"""Export debug frames and per-shot outcome debug images."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
import pandas as pd

from src.analysis.release_link import analyze_release_linkage
from src.utils.scalars import as_float
from src.analysis.shot_detector import GroupedShotAttempt
from src.vision.hoop_zones import corridor_half_width, resolve_rim_scoring_zone
from src.vision.overlay_renderer import OverlayRenderer


def _release_marker_from_pose(
    pose_row: Optional[pd.Series], shooting_side: str
) -> Optional[Tuple[int, int]]:
    if pose_row is None:
        return None
    side = shooting_side if shooting_side in ("left", "right") else "right"
    wx = as_float(pose_row.get(f"{side}_wrist_x"))
    wy = as_float(pose_row.get(f"{side}_wrist_y"))
    if wx is None or wy is None:
        for s in ("right", "left"):
            wx = as_float(pose_row.get(f"{s}_wrist_x"))
            wy = as_float(pose_row.get(f"{s}_wrist_y"))
            if wx is not None and wy is not None:
                break
    if wx is None or wy is None:
        return None
    return int(wx), int(wy)


def _release_point_float(
    pose_row: Optional[pd.Series], shooting_side: str
) -> Optional[Tuple[float, float]]:
    pt = _release_marker_from_pose(pose_row, shooting_side)
    return (float(pt[0]), float(pt[1])) if pt else None


def _pick_debug_frame(
    attempt: GroupedShotAttempt,
    outcome_row: Optional[pd.Series],
    shot_track: pd.DataFrame,
) -> int:
    outcome_frame = (
        as_float(outcome_row.get("outcome_frame")) if outcome_row is not None else None
    )
    if outcome_frame is not None:
        return int(outcome_frame)
    if not shot_track.empty:
        near_hoop = shot_track.sort_values("frame_index")
        return int(near_hoop.iloc[len(near_hoop) // 2]["frame_index"])
    return attempt.peak_frame


def _draw_shot_track(frame: np.ndarray, shot_track: pd.DataFrame) -> None:
    if shot_track.empty:
        return
    pts_detected: List[Tuple[int, int]] = []
    pts_interp: List[Tuple[int, int]] = []
    for _, row in shot_track.sort_values("frame_index").iterrows():
        interpolated = int(row.get("interpolated", 0)) == 1
        if int(row.get("rejected_jump", 0)) == 1 and not interpolated:
            # Rejected detection kept as raw evidence; not part of the track.
            continue
        pt = (int(row["cx"]), int(row["cy"]))
        if interpolated:
            pts_interp.append(pt)
        else:
            pts_detected.append(pt)
    if len(pts_detected) >= 2:
        cv2.polylines(
            frame,
            [np.array(pts_detected, dtype=np.int32)],
            False,
            (0, 165, 255),
            2,
            cv2.LINE_AA,
        )
    for pt in pts_detected:
        cv2.circle(frame, pt, 4, (0, 165, 255), -1)
    for pt in pts_interp:
        cv2.circle(frame, pt, 3, (160, 160, 160), 1)


def _annotate_debug_frame(
    frame: np.ndarray,
    *,
    manual_hoop_box: Optional[Dict[str, float]],
    manual_rim_zone: Optional[Dict[str, float]] = None,
    detections: Optional[List[Dict]],
    release_marker: Optional[Tuple[int, int]],
    release_pt: Optional[Tuple[float, float]] = None,
    first_linked: Optional[Tuple[float, float]] = None,
    shot_label: str,
    extra_lines: Optional[List[str]] = None,
    shot_track: Optional[pd.DataFrame] = None,
) -> np.ndarray:
    out = frame.copy()
    h, w = out.shape[:2]
    renderer = OverlayRenderer()

    rim = None
    if manual_hoop_box is not None:
        rim = resolve_rim_scoring_zone(manual_hoop_box, manual_rim_zone)
        renderer._draw_hoop_region(out, manual_hoop_box)
        if rim is not None:
            renderer._draw_rim_scoring_zone(out, rim)
        if release_pt is not None and rim is not None:
            renderer.draw_release_corridor(
                out,
                release_pt,
                (rim["cx"], rim["cy"]),
                corridor_half_width(manual_hoop_box),
            )

    if shot_track is not None:
        _draw_shot_track(out, shot_track)

    if detections:
        renderer._draw_detections(out, detections)

    if release_marker is not None:
        cv2.circle(out, release_marker, 10, (0, 255, 0), 2)
        cv2.putText(
            out,
            "release",
            (release_marker[0] + 12, release_marker[1] - 8),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (0, 255, 0),
            1,
            cv2.LINE_AA,
        )

    if first_linked is not None:
        lx, ly = int(first_linked[0]), int(first_linked[1])
        cv2.circle(out, (lx, ly), 8, (255, 0, 255), 2)
        cv2.putText(
            out,
            "1st linked",
            (lx + 10, ly + 4),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.42,
            (255, 0, 255),
            1,
            cv2.LINE_AA,
        )

    y = 24
    cv2.putText(
        out,
        shot_label,
        (10, y),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.6,
        (0, 255, 255),
        2,
        cv2.LINE_AA,
    )
    y += 22
    for line in extra_lines or []:
        cv2.putText(
            out,
            line[:95],
            (10, y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.4,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )
        y += 17

    cv2.putText(
        out,
        f"{w}x{h}",
        (10, h - 10),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.45,
        (200, 200, 200),
        1,
        cv2.LINE_AA,
    )
    return out


def export_shot_debug_frames(
    frames_buffer: List[Tuple[int, np.ndarray]],
    grouped_attempts: List[GroupedShotAttempt],
    detections_by_frame: Dict[int, List[Dict]],
    output_dir: Path,
    manual_hoop_box: Optional[Dict[str, float]] = None,
    manual_rim_zone: Optional[Dict[str, float]] = None,
    pose_rows: Optional[pd.DataFrame] = None,
    shot_indices: Optional[List[int]] = None,
) -> List[Path]:
    if not grouped_attempts or not frames_buffer:
        return []

    frame_map = {fi: frame for fi, frame in frames_buffer}
    if shot_indices is None:
        n = len(grouped_attempts)
        if n >= 7:
            shot_indices = [1, 4, 7]
        elif n >= 4:
            shot_indices = [1, n // 2 + 1, n]
        elif n >= 1:
            shot_indices = [1]
        else:
            return []

    attempt_by_id = {g.shot_id: g for g in grouped_attempts}
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    saved: List[Path] = []

    for shot_id in shot_indices:
        attempt = attempt_by_id.get(shot_id)
        if attempt is None:
            continue
        release_frame = attempt.peak_frame
        frame = frame_map.get(release_frame)
        if frame is None:
            continue

        pose_row = None
        if pose_rows is not None and not pose_rows.empty:
            matches = pose_rows[pose_rows["frame_index"] == release_frame]
            if not matches.empty:
                pose_row = matches.iloc[0]

        release_marker = _release_marker_from_pose(pose_row, attempt.shooting_side)
        release_pt = _release_point_float(pose_row, attempt.shooting_side)
        annotated = _annotate_debug_frame(
            frame,
            manual_hoop_box=manual_hoop_box,
            manual_rim_zone=manual_rim_zone,
            detections=detections_by_frame.get(release_frame),
            release_marker=release_marker,
            release_pt=release_pt,
            shot_label=f"Shot #{shot_id} release frame {release_frame}",
        )
        out_path = output_dir / f"debug_frame_shot_{shot_id:03d}.jpg"
        cv2.imwrite(str(out_path), annotated)
        saved.append(out_path)

    return saved


def export_shot_outcome_debug_images(
    frames_buffer: List[Tuple[int, np.ndarray]],
    grouped_attempts: List[GroupedShotAttempt],
    outcomes_df: pd.DataFrame,
    ball_tracks_df: pd.DataFrame,
    detections_by_frame: Dict[int, List[Dict]],
    output_dir: Path,
    manual_hoop_box: Optional[Dict[str, float]] = None,
    manual_rim_zone: Optional[Dict[str, float]] = None,
    pose_rows: Optional[pd.DataFrame] = None,
) -> List[Path]:
    if not grouped_attempts or not frames_buffer:
        return []

    frame_map = {fi: frame for fi, frame in frames_buffer}
    outcomes_by_id: Dict[int, pd.Series] = {}
    if outcomes_df is not None and not outcomes_df.empty:
        for _, row in outcomes_df.iterrows():
            outcomes_by_id[int(row["shot_id"])] = row

    debug_dir = Path(output_dir) / "debug_shots"
    debug_dir.mkdir(parents=True, exist_ok=True)
    saved: List[Path] = []
    rim = (
        resolve_rim_scoring_zone(manual_hoop_box, manual_rim_zone)
        if manual_hoop_box
        else None
    )

    for attempt in grouped_attempts:
        shot_id = attempt.shot_id
        outcome_row = outcomes_by_id.get(shot_id)
        win_start = (
            int(outcome_row["search_start_frame"])
            if outcome_row is not None
            else attempt.start_frame
        )
        win_end = (
            int(outcome_row["search_end_frame"])
            if outcome_row is not None
            else attempt.end_frame
        )

        shot_track = pd.DataFrame()
        if ball_tracks_df is not None and not ball_tracks_df.empty:
            shot_track = ball_tracks_df[
                (ball_tracks_df["frame_index"] >= win_start)
                & (ball_tracks_df["frame_index"] <= win_end)
            ].copy()

        debug_frame_idx = _pick_debug_frame(attempt, outcome_row, shot_track)
        frame = frame_map.get(debug_frame_idx)
        if frame is None:
            frame = frame_map.get(attempt.peak_frame)
        if frame is None:
            continue

        pose_row = None
        if pose_rows is not None and not pose_rows.empty:
            matches = pose_rows[pose_rows["frame_index"] == attempt.peak_frame]
            if not matches.empty:
                pose_row = matches.iloc[0]

        release_marker = _release_marker_from_pose(pose_row, attempt.shooting_side)
        release_pt = _release_point_float(pose_row, attempt.shooting_side)

        first_linked = None
        if manual_hoop_box is not None and rim is not None and not shot_track.empty:
            link = analyze_release_linkage(
                (
                    shot_track[shot_track["track_valid"] == 1]
                    if "track_valid" in shot_track.columns
                    else shot_track
                ),
                attempt.peak_frame,
                release_pt,
                rim,
                manual_hoop_box,
            )
            if link.first_linked_cx is not None and link.first_linked_cy is not None:
                first_linked = (link.first_linked_cx, link.first_linked_cy)

        outcome = outcome_row.get("outcome", "uncertain") if outcome_row is not None else "uncertain"
        reason = outcome_row.get("make_miss_reason", "") if outcome_row is not None else ""
        link_method = (
            outcome_row.get("release_link_method", "not_linked")
            if outcome_row is not None
            else "not_linked"
        )
        extra = [
            f"outcome: {outcome}",
            f"link: {link_method}",
            f"reason: {reason}",
        ]
        if outcome_row is not None:
            extra.append(
                f"non_interp_hoop={outcome_row.get('non_interpolated_points_near_hoop')} "
                f"toward_rim={outcome_row.get('moving_toward_rim')}"
            )

        annotated = _annotate_debug_frame(
            frame,
            manual_hoop_box=manual_hoop_box,
            manual_rim_zone=manual_rim_zone,
            detections=detections_by_frame.get(debug_frame_idx),
            release_marker=release_marker,
            release_pt=release_pt,
            first_linked=first_linked,
            shot_label=f"Shot #{shot_id} @ frame {debug_frame_idx}",
            extra_lines=extra,
            shot_track=shot_track,
        )
        out_path = debug_dir / f"shot_{shot_id:03d}_debug.jpg"
        cv2.imwrite(str(out_path), annotated)
        saved.append(out_path)

    return saved
