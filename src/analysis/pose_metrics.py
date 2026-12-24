"""Aggregate session-level pose and motion metrics."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import numpy as np

from src.analysis.movement_tracker import MovementSummary
from src.analysis.shot_detector import GroupedShotAttempt, ShotCandidate
from src.vision.pose_tracker import FramePose


def _mean_or_none(values: List[float]) -> Optional[float]:
    return float(np.mean(values)) if values else None


def _round_or_none(value: Optional[float], ndigits: int) -> Optional[float]:
    return round(value, ndigits) if value is not None else None


POSE_ATTEMPT_NOTE = (
    "estimated_shot_attempts are grouped pose-based heuristic events; "
    "raw_shot_candidates are supporting frame-level rule triggers. "
    "Not confirmed makes, misses, or verified shots."
)


@dataclass
class SessionMetrics:
    # None means unknown (no frames, or no usable fps), never zero.
    duration_sec: Optional[float]
    frames_processed: int
    pose_detection_rate: Optional[float]
    estimated_path_length: float
    direction_changes: int
    raw_shot_candidates: int
    estimated_shot_attempts: int
    average_elbow_angle: Optional[float]
    # Legacy "knee angle" = thigh inclination against vertical, not knee flexion.
    average_knee_angle: Optional[float]
    tracking_quality: Optional[float]
    shot_cooldown_sec: float
    average_knee_flexion: Optional[float] = None
    shot_detection_note: str = POSE_ATTEMPT_NOTE

    def to_dict(self) -> Dict[str, Any]:
        return {
            "duration_sec": _round_or_none(self.duration_sec, 3),
            "frames_processed": self.frames_processed,
            "pose_detection_rate": _round_or_none(self.pose_detection_rate, 4),
            "estimated_path_length_px": round(self.estimated_path_length, 2),
            "direction_changes": self.direction_changes,
            "estimated_shot_attempts": self.estimated_shot_attempts,
            "raw_shot_candidates": self.raw_shot_candidates,
            "shot_cooldown_sec": round(self.shot_cooldown_sec, 3),
            "shot_detection_note": self.shot_detection_note,
            "average_elbow_angle_deg": _round_or_none(self.average_elbow_angle, 2),
            "average_knee_angle_deg": _round_or_none(self.average_knee_angle, 2),
            "average_thigh_inclination_deg": _round_or_none(self.average_knee_angle, 2),
            "average_knee_flexion_deg": _round_or_none(self.average_knee_flexion, 2),
            "knee_metric_note": (
                "average_knee_angle_deg is the legacy thigh inclination against vertical "
                "(same value as average_thigh_inclination_deg), not knee flexion. "
                "average_knee_flexion_deg is the hip-knee-ankle angle over frames with a "
                "visible ankle; null when no frame had one."
            ),
            "tracking_quality": _round_or_none(self.tracking_quality, 4),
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
    rate = detected / n if n else None

    elbow_angles: List[float] = []
    knee_angles: List[float] = []
    flexion_angles: List[float] = []
    qualities: List[float] = []

    for p in poses:
        if not p.detected:
            continue
        if p.tracking_quality is not None:
            qualities.append(p.tracking_quality)
        for ang in (p.left_elbow_angle, p.right_elbow_angle):
            if ang is not None:
                elbow_angles.append(ang)
        for ang in (p.left_knee_angle, p.right_knee_angle):
            if ang is not None:
                knee_angles.append(ang)
        for ang in (p.left_knee_flexion_deg, p.right_knee_flexion_deg):
            if ang is not None:
                flexion_angles.append(ang)

    duration = n / fps if fps > 0 else None

    return SessionMetrics(
        duration_sec=duration,
        frames_processed=n,
        pose_detection_rate=rate,
        estimated_path_length=movement.path_length,
        direction_changes=movement.direction_changes,
        raw_shot_candidates=len(candidates),
        estimated_shot_attempts=len(grouped_attempts),
        average_elbow_angle=_mean_or_none(elbow_angles),
        average_knee_angle=_mean_or_none(knee_angles),
        tracking_quality=_mean_or_none(qualities),
        shot_cooldown_sec=shot_cooldown_sec,
        average_knee_flexion=_mean_or_none(flexion_angles),
    )
