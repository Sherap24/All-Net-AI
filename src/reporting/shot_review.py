"""Per-shot review clip export and CSV scaffold generation."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import pandas as pd

from src.analysis.shot_detector import GroupedShotAttempt
from src.vision.hoop_zones import PIPELINE_HOOP_BOX_KIND, resolve_rim_scoring_zone
from src.utils.frames import FrameSource, as_frame_map, total_frames_of
from src.vision.overlay_renderer import OverlayRenderer

DEFAULT_CLIP_PRE_SEC = 0.75
DEFAULT_CLIP_POST_SEC = 1.5


def compute_review_window(
    attempt: GroupedShotAttempt,
    fps: float,
    total_frames: int,
    pre_sec: float = DEFAULT_CLIP_PRE_SEC,
    post_sec: float = DEFAULT_CLIP_POST_SEC,
) -> Tuple[int, int]:
    """Return inclusive review clip bounds around one grouped attempt."""
    fps = fps if fps > 0 else 30.0
    pre_frames = max(0, int(round(pre_sec * fps)))
    post_frames = max(0, int(round(post_sec * fps)))
    clip_start = max(0, int(attempt.start_frame) - pre_frames)
    clip_end = min(max(0, total_frames - 1), int(attempt.end_frame) + post_frames)
    if clip_end < clip_start:
        clip_end = clip_start
    return clip_start, clip_end


def build_shot_review_table(
    grouped_attempts: Sequence[GroupedShotAttempt],
    outcomes_df: Optional[pd.DataFrame],
    fps: float,
    total_frames: int,
    pre_sec: float = DEFAULT_CLIP_PRE_SEC,
    post_sec: float = DEFAULT_CLIP_POST_SEC,
) -> pd.DataFrame:
    """Build a manual-review scaffold aligned to the exported shot clips."""
    rows: List[Dict[str, object]] = []
    outcomes_by_id: Dict[int, pd.Series] = {}
    if outcomes_df is not None and not outcomes_df.empty and "shot_id" in outcomes_df.columns:
        outcomes_by_id = {
            int(row["shot_id"]): row for _, row in outcomes_df.iterrows()
        }

    for attempt in grouped_attempts:
        clip_start, clip_end = compute_review_window(
            attempt,
            fps,
            total_frames,
            pre_sec=pre_sec,
            post_sec=post_sec,
        )
        outcome_row = outcomes_by_id.get(int(attempt.shot_id))
        rows.append(
            {
                "shot_id": int(attempt.shot_id),
                "clip_filename": f"shot_{int(attempt.shot_id):03d}.mp4",
                "clip_start_frame": clip_start,
                "clip_end_frame": clip_end,
                "attempt_start_frame": int(attempt.start_frame),
                "release_frame": int(attempt.peak_frame),
                "attempt_end_frame": int(attempt.end_frame),
                "shooting_side": attempt.shooting_side,
                "estimated_outcome": (
                    outcome_row.get("outcome", "") if outcome_row is not None else ""
                ),
                "estimated_outcome_confidence": (
                    outcome_row.get("outcome_confidence", "")
                    if outcome_row is not None
                    else ""
                ),
                "estimated_reason": (
                    outcome_row.get("make_miss_reason", "")
                    if outcome_row is not None
                    else ""
                ),
                "manual_attempt_label": "",
                "manual_outcome_label": "",
                "manual_release_frame": "",
                "review_notes": "",
            }
        )

    return pd.DataFrame(rows)


def export_shot_review_clips(
    frames_buffer: FrameSource,
    poses: Sequence[object],
    grouped_attempts: Sequence[GroupedShotAttempt],
    outcomes_df: Optional[pd.DataFrame],
    detections_by_frame: Dict[int, List[Dict]],
    output_dir: Path,
    fps: float,
    manual_hoop_box: Optional[Dict[str, float]] = None,
    manual_rim_zone: Optional[Dict[str, float]] = None,
    pre_sec: float = DEFAULT_CLIP_PRE_SEC,
    post_sec: float = DEFAULT_CLIP_POST_SEC,
    total_frames: Optional[int] = None,
) -> List[Path]:
    """Export one annotated review clip per grouped shot attempt."""
    frame_map = as_frame_map(frames_buffer)
    if not frame_map or not grouped_attempts:
        return []

    output_dir = Path(output_dir) / "shots"
    output_dir.mkdir(parents=True, exist_ok=True)

    fps = fps if fps > 0 else 30.0
    pose_map = {
        int(getattr(pose, "frame_index")): pose
        for pose in poses
        if hasattr(pose, "frame_index")
    }
    if total_frames is None:
        total_frames = total_frames_of(frames_buffer)

    outcomes_by_id: Dict[int, pd.Series] = {}
    if outcomes_df is not None and not outcomes_df.empty and "shot_id" in outcomes_df.columns:
        outcomes_by_id = {
            int(row["shot_id"]): row for _, row in outcomes_df.iterrows()
        }

    renderer = OverlayRenderer()
    saved_paths: List[Path] = []

    for attempt in grouped_attempts:
        clip_start, clip_end = compute_review_window(
            attempt,
            fps,
            total_frames,
            pre_sec=pre_sec,
            post_sec=post_sec,
        )
        first_frame = frame_map.get(clip_start)
        if first_frame is None:
            continue

        h, w = first_frame.shape[:2]
        out_path = output_dir / f"shot_{int(attempt.shot_id):03d}.mp4"
        writer = cv2.VideoWriter(
            str(out_path),
            cv2.VideoWriter_fourcc(*"mp4v"),
            fps,
            (w, h),
        )
        outcome_row = outcomes_by_id.get(int(attempt.shot_id))
        outcome_label = (
            str(outcome_row.get("outcome", "pending")).strip()
            if outcome_row is not None
            else "pending"
        )
        rim_zone = (
            resolve_rim_scoring_zone(manual_hoop_box, manual_rim_zone, PIPELINE_HOOP_BOX_KIND)
            if manual_hoop_box is not None
            else None
        )

        for frame_index in range(clip_start, clip_end + 1):
            frame = frame_map.get(frame_index)
            if frame is None:
                continue
            pose = pose_map.get(frame_index)
            secondary = (
                f"Release frame {attempt.peak_frame}"
                if frame_index == attempt.peak_frame
                else f"Frames {clip_start}-{clip_end} | Outcome {outcome_label}"
            )
            annotated = renderer.draw(
                frame,
                pose,
                label=f"Shot #{int(attempt.shot_id)} | {outcome_label}",
                secondary_label=secondary,
                detections=detections_by_frame.get(frame_index),
                hoop_box=manual_hoop_box,
                rim_zone=rim_zone,
                show_debug_overlays=False,
            )
            writer.write(annotated)

        writer.release()
        saved_paths.append(out_path)

    return saved_paths
