"""Aggregate session-level pose and motion metrics."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import numpy as np

from src.analysis.movement_tracker import MovementSummary
from src.analysis.shot_detector import GroupedShotAttempt, ShotCandidate
from src.vision.pose_tracker import FramePose


@dataclass
class SessionMetrics:
    duration_sec: float
    frames_processed: int
    pose_detection_rate: float
    estimated_path_length: float
    direction_changes: int
    raw_shot_candidates: int
    estimated_shot_attempts: int
    average_elbow_angle: Optional[float]
    average_knee_angle: Optional[float]
    tracking_quality: float
    shot_cooldown_sec: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "duration_sec": round(self.duration_sec, 3),
            "frames_processed": self.frames_processed,
            "pose_detection_rate": round(self.pose_detection_rate, 4),
            "estimated_path_length_px": round(self.estimated_path_length, 2),
            "direction_changes": self.direction_changes,
            "estimated_shot_attempts": self.estimated_shot_attempts,
            "raw_shot_candidates": self.raw_shot_candidates,
            "shot_cooldown_sec": round(self.shot_cooldown_sec, 3),
            "shot_detection_note": (
                "estimated_shot_attempts are grouped pose-based heuristic events; "
                "raw_shot_candidates are supporting frame-level rule triggers. "
                "Not confirmed makes, misses, or verified shots."
            ),
            "average_elbow_angle_deg": (
                round(self.average_elbow_angle, 2)
                if self.average_elbow_angle is not None
                else None
            ),
            "average_knee_angle_deg": (
                round(self.average_knee_angle, 2)
                if self.average_knee_angle is not None
                else None
            ),
            "tracking_quality": round(self.tracking_quality, 4),
            "demo_note": (
                "Rule-based pose analytics demo. Transferable patterns: "
                "body-center tracking, joint angles, zone/path metrics — "
                "applicable to construction ergonomics and safety monitoring."
            ),
        }


def compute_session_metrics(
    poses: List[FramePose],
    movement: MovementSummary,
    candidates: List[ShotCandidate],
    grouped_attempts: List[GroupedShotAttempt],
    fps: float,
    shot_cooldown_sec: float,
) -> SessionMetrics:
    n = len(poses)
    detected = sum(1 for p in poses if p.detected)
    rate = detected / n if n else 0.0

    elbow_angles: List[float] = []
    knee_angles: List[float] = []
    qualities: List[float] = []

    for p in poses:
        if not p.detected:
            continue
        qualities.append(p.tracking_quality)
        for ang in (p.left_elbow_angle, p.right_elbow_angle):
            if ang is not None:
                elbow_angles.append(ang)
        for ang in (p.left_knee_angle, p.right_knee_angle):
            if ang is not None:
                knee_angles.append(ang)

    duration = n / fps if fps > 0 else 0.0

    return SessionMetrics(
        duration_sec=duration,
        frames_processed=n,
        pose_detection_rate=rate,
        estimated_path_length=movement.path_length,
        direction_changes=movement.direction_changes,
        raw_shot_candidates=len(candidates),
        estimated_shot_attempts=len(grouped_attempts),
        average_elbow_angle=float(np.mean(elbow_angles)) if elbow_angles else None,
        average_knee_angle=float(np.mean(knee_angles)) if knee_angles else None,
        tracking_quality=float(np.mean(qualities)) if qualities else 0.0,
        shot_cooldown_sec=shot_cooldown_sec,
    )
