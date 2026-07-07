"""MediaPipe Pose tracking and landmark utilities."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import cv2
import mediapipe as mp
import numpy as np

# MediaPipe Pose landmark indices (subset used by this demo)
NOSE = 0
LEFT_SHOULDER, RIGHT_SHOULDER = 11, 12
LEFT_ELBOW, RIGHT_ELBOW = 13, 14
LEFT_WRIST, RIGHT_WRIST = 15, 16
LEFT_HIP, RIGHT_HIP = 23, 24
LEFT_KNEE, RIGHT_KNEE = 25, 26

VISIBILITY_MIN = 0.5


@dataclass
class LandmarkPoint:
    x: float
    y: float
    z: float
    visibility: float


@dataclass
class FramePose:
    """Pose results for a single frame."""

    frame_index: int
    detected: bool
    landmarks: Dict[str, LandmarkPoint] = field(default_factory=dict)
    body_center: Optional[Tuple[float, float]] = None
    left_elbow_angle: Optional[float] = None
    right_elbow_angle: Optional[float] = None
    left_knee_angle: Optional[float] = None
    right_knee_angle: Optional[float] = None
    tracking_quality: float = 0.0

    def to_flat_dict(self) -> Dict[str, Any]:
        """Flatten landmarks for CSV export."""
        row: Dict[str, Any] = {
            "frame_index": self.frame_index,
            "detected": int(self.detected),
            "body_center_x": self.body_center[0] if self.body_center else None,
            "body_center_y": self.body_center[1] if self.body_center else None,
            "left_elbow_angle": self.left_elbow_angle,
            "right_elbow_angle": self.right_elbow_angle,
            "left_knee_angle": self.left_knee_angle,
            "right_knee_angle": self.right_knee_angle,
            "tracking_quality": self.tracking_quality,
        }
        for name, pt in self.landmarks.items():
            row[f"{name}_x"] = pt.x
            row[f"{name}_y"] = pt.y
            row[f"{name}_vis"] = pt.visibility
        return row


def _angle_deg(
    a: Tuple[float, float], b: Tuple[float, float], c: Tuple[float, float]
) -> Optional[float]:
    """Angle at point b formed by segments ba and bc."""
    try:
        ba = np.array([a[0] - b[0], a[1] - b[1]], dtype=float)
        bc = np.array([c[0] - b[0], c[1] - b[1]], dtype=float)
        norm_ba = np.linalg.norm(ba)
        norm_bc = np.linalg.norm(bc)
        if norm_ba < 1e-6 or norm_bc < 1e-6:
            return None
        cos_angle = np.clip(np.dot(ba, bc) / (norm_ba * norm_bc), -1.0, 1.0)
        return float(math.degrees(math.acos(cos_angle)))
    except (ValueError, FloatingPointError):
        return None


def _get_lm(
    lms: Any, idx: int, name: str, w: int, h: int
) -> Optional[LandmarkPoint]:
    if lms is None or idx >= len(lms.landmark):
        return None
    lm = lms.landmark[idx]
    return LandmarkPoint(
        x=lm.x * w,
        y=lm.y * h,
        z=lm.z,
        visibility=float(getattr(lm, "visibility", 1.0)),
    )


class PoseTracker:
    """Process frames with MediaPipe Pose."""

    TRACKED_NAMES = {
        NOSE: "nose",
        LEFT_SHOULDER: "left_shoulder",
        RIGHT_SHOULDER: "right_shoulder",
        LEFT_ELBOW: "left_elbow",
        RIGHT_ELBOW: "right_elbow",
        LEFT_WRIST: "left_wrist",
        RIGHT_WRIST: "right_wrist",
        LEFT_HIP: "left_hip",
        RIGHT_HIP: "right_hip",
        LEFT_KNEE: "left_knee",
        RIGHT_KNEE: "right_knee",
    }

    def __init__(self, min_detection_confidence: float = 0.5):
        self._mp_pose = mp.solutions.pose
        self._pose = self._mp_pose.Pose(
            static_image_mode=False,
            model_complexity=1,
            min_detection_confidence=min_detection_confidence,
            min_tracking_confidence=0.5,
        )

    def process(self, frame_index: int, frame_bgr: np.ndarray) -> FramePose:
        h, w = frame_bgr.shape[:2]
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        results = self._pose.process(rgb)

        if not results.pose_landmarks:
            return FramePose(frame_index=frame_index, detected=False)

        lms = results.pose_landmarks
        landmarks: Dict[str, LandmarkPoint] = {}
        visibilities: List[float] = []

        for idx, name in self.TRACKED_NAMES.items():
            pt = _get_lm(lms, idx, name, w, h)
            if pt is not None:
                landmarks[name] = pt
                visibilities.append(pt.visibility)

        body_center = self._hip_midpoint(landmarks)
        le = self._joint_angle(landmarks, "left_shoulder", "left_elbow", "left_wrist")
        re = self._joint_angle(landmarks, "right_shoulder", "right_elbow", "right_wrist")
        lk = self._knee_angle(landmarks, "left")
        rk = self._knee_angle(landmarks, "right")

        quality = float(np.mean(visibilities)) if visibilities else 0.0

        return FramePose(
            frame_index=frame_index,
            detected=True,
            landmarks=landmarks,
            body_center=body_center,
            left_elbow_angle=le,
            right_elbow_angle=re,
            left_knee_angle=lk,
            right_knee_angle=rk,
            tracking_quality=quality,
        )

    @staticmethod
    def _hip_midpoint(landmarks: Dict[str, LandmarkPoint]) -> Optional[Tuple[float, float]]:
        lh = landmarks.get("left_hip")
        rh = landmarks.get("right_hip")
        if lh is None or rh is None:
            return None
        if lh.visibility < VISIBILITY_MIN or rh.visibility < VISIBILITY_MIN:
            # Fall back to single visible hip
            if lh.visibility >= VISIBILITY_MIN:
                return (lh.x, lh.y)
            if rh.visibility >= VISIBILITY_MIN:
                return (rh.x, rh.y)
            return None
        return ((lh.x + rh.x) / 2.0, (lh.y + rh.y) / 2.0)

    @staticmethod
    def _joint_angle(
        landmarks: Dict[str, LandmarkPoint],
        a_name: str,
        b_name: str,
        c_name: str,
    ) -> Optional[float]:
        a, b, c = landmarks.get(a_name), landmarks.get(b_name), landmarks.get(c_name)
        if not all((a, b, c)):
            return None
        if min(a.visibility, b.visibility, c.visibility) < VISIBILITY_MIN:
            return None
        return _angle_deg((a.x, a.y), (b.x, b.y), (c.x, c.y))

    @staticmethod
    def _knee_angle(landmarks: Dict[str, LandmarkPoint], side: str) -> Optional[float]:
        """Hip-knee angle using hip, knee, and a downward vertical reference from knee."""
        hip = landmarks.get(f"{side}_hip")
        knee = landmarks.get(f"{side}_knee")
        if hip is None or knee is None:
            return None
        if hip.visibility < VISIBILITY_MIN or knee.visibility < VISIBILITY_MIN:
            return None
        # Reference point below knee (vertical leg proxy when ankle not tracked)
        ref = (knee.x, knee.y + max(30.0, abs(knee.y - hip.y) * 0.5))
        return _angle_deg((hip.x, hip.y), (knee.x, knee.y), ref)

    def close(self) -> None:
        self._pose.close()

    def get_connections(self) -> List[Tuple[int, int]]:
        return list(self._mp_pose.POSE_CONNECTIONS)
