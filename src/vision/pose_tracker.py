"""MediaPipe Pose tracking and landmark utilities."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import cv2
import mediapipe as mp
import numpy as np

from src.vision.person_roi import PersonROIProposer, Roi, expand_roi

# MediaPipe Pose landmark indices (subset used by this demo)
NOSE = 0
LEFT_SHOULDER, RIGHT_SHOULDER = 11, 12
LEFT_ELBOW, RIGHT_ELBOW = 13, 14
LEFT_WRIST, RIGHT_WRIST = 15, 16
LEFT_HIP, RIGHT_HIP = 23, 24
LEFT_KNEE, RIGHT_KNEE = 25, 26
LEFT_ANKLE, RIGHT_ANKLE = 27, 28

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
    # Legacy "knee angle": hip-knee against a downward vertical, i.e. thigh
    # inclination, NOT knee flexion. Kept for artifact compatibility; see the
    # *_thigh_inclination_deg aliases and *_knee_flexion_deg below.
    left_knee_angle: Optional[float] = None
    right_knee_angle: Optional[float] = None
    # None means no detected landmarks to average, not zero quality.
    tracking_quality: Optional[float] = None
    # Where the pose came from and, when there is none, why. These separate a
    # person-detection miss from a drawing/coordinate problem in the CSV.
    source: str = "full_frame"
    failure_reason: Optional[str] = None
    roi: Optional[Tuple[int, int, int, int]] = None
    # True hip-knee-ankle angle at the knee (180 = straight leg). None when the
    # ankle is missing or low visibility.
    left_knee_flexion_deg: Optional[float] = None
    right_knee_flexion_deg: Optional[float] = None

    @property
    def left_thigh_inclination_deg(self) -> Optional[float]:
        return self.left_knee_angle

    @property
    def right_thigh_inclination_deg(self) -> Optional[float]:
        return self.right_knee_angle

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
            "left_thigh_inclination_deg": self.left_thigh_inclination_deg,
            "right_thigh_inclination_deg": self.right_thigh_inclination_deg,
            "left_knee_flexion_deg": self.left_knee_flexion_deg,
            "right_knee_flexion_deg": self.right_knee_flexion_deg,
            "tracking_quality": self.tracking_quality,
            "pose_source": self.source if self.detected else "none",
            "pose_failure_reason": self.failure_reason,
            "pose_roi_x1": self.roi[0] if self.roi else None,
            "pose_roi_y1": self.roi[1] if self.roi else None,
            "pose_roi_x2": self.roi[2] if self.roi else None,
            "pose_roi_y2": self.roi[3] if self.roi else None,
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
        LEFT_ANKLE: "left_ankle",
        RIGHT_ANKLE: "right_ankle",
    }
    # Landmarks that define tracking quality and ROI plausibility. Ankles are
    # excluded so adding them does not change either existing behaviour.
    LEGACY_LANDMARKS = frozenset(
        {
            "nose", "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
            "left_wrist", "right_wrist", "left_hip", "right_hip", "left_knee", "right_knee",
        }
    )

    FAIL_NO_CANDIDATE = "no_person_candidate"
    FAIL_ROI_NO_POSE = "roi_pose_not_found"
    FAIL_ROI_REJECTED = "roi_pose_rejected"
    FAIL_FULL_FRAME = "full_frame_pose_not_found"

    def __init__(
        self,
        min_detection_confidence: float = 0.5,
        enable_roi_retry: bool = True,
        roi_target_height: int = 512,
        full_pose: Any = None,
        roi_pose: Any = None,
        roi_proposer: Optional[PersonROIProposer] = None,
    ):
        """
        ``enable_roi_retry`` re-runs the same Pose model on an enlarged crop of
        the moving player when the full frame yields nothing. No new model is
        added. ``full_pose`` / ``roi_pose`` are injectable for tests.
        """
        needs_mp = full_pose is None or (enable_roi_retry and roi_pose is None)
        self._mp_pose = mp.solutions.pose if needs_mp else None
        self._pose = full_pose or self._mp_pose.Pose(
            static_image_mode=False,
            model_complexity=1,
            min_detection_confidence=min_detection_confidence,
            min_tracking_confidence=0.5,
        )
        self._roi_pose = None
        self._roi_proposer = None
        if enable_roi_retry:
            self._roi_pose = roi_pose or self._mp_pose.Pose(
                static_image_mode=True,
                model_complexity=1,
                min_detection_confidence=min_detection_confidence,
            )
            self._roi_proposer = roi_proposer or PersonROIProposer()
        self._roi_target_height = int(roi_target_height)

    def process(self, frame_index: int, frame_bgr: np.ndarray) -> FramePose:
        h, w = frame_bgr.shape[:2]
        # The proposer must see every frame to learn the background.
        person_roi = self._roi_proposer.observe(frame_bgr) if self._roi_proposer else None

        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        results = self._pose.process(rgb)
        if results.pose_landmarks:
            return self._frame_pose(frame_index, results.pose_landmarks, w, h)

        if self._roi_pose is None:
            return FramePose(
                frame_index=frame_index, detected=False, failure_reason=self.FAIL_FULL_FRAME
            )
        if person_roi is None:
            return FramePose(
                frame_index=frame_index, detected=False, failure_reason=self.FAIL_NO_CANDIDATE
            )
        return self._process_roi(frame_index, frame_bgr, person_roi)

    def _process_roi(self, frame_index: int, frame_bgr: np.ndarray, person_roi: Roi) -> FramePose:
        h, w = frame_bgr.shape[:2]
        crop_roi = expand_roi(person_roi, w, h)
        crop = frame_bgr[crop_roi.y1 : crop_roi.y2, crop_roi.x1 : crop_roi.x2]
        if crop.size == 0 or crop_roi.width < 8 or crop_roi.height < 8:
            return FramePose(
                frame_index=frame_index,
                detected=False,
                failure_reason=self.FAIL_NO_CANDIDATE,
            )
        scale = max(1.0, self._roi_target_height / float(crop_roi.height))
        big = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        res = self._roi_pose.process(cv2.cvtColor(big, cv2.COLOR_BGR2RGB))
        if not res.pose_landmarks:
            return FramePose(
                frame_index=frame_index,
                detected=False,
                failure_reason=self.FAIL_ROI_NO_POSE,
                roi=crop_roi.as_tuple(),
            )
        # Normalized landmarks are relative to the crop: map back to the full
        # frame so the overlay, movement path and shot logic share one space.
        fp = self._frame_pose(
            frame_index,
            res.pose_landmarks,
            crop_roi.width,
            crop_roi.height,
            x_off=crop_roi.x1,
            y_off=crop_roi.y1,
            source="roi",
            roi=crop_roi.as_tuple(),
        )
        if not self._roi_pose_plausible(fp, crop_roi, person_roi):
            return FramePose(
                frame_index=frame_index,
                detected=False,
                failure_reason=self.FAIL_ROI_REJECTED,
                roi=crop_roi.as_tuple(),
            )
        return fp

    @staticmethod
    def _roi_pose_plausible(fp: FramePose, crop_roi: Roi, person_roi: Roi) -> bool:
        """Reject a crop pose that is low quality or not on the proposed player."""
        if fp.tracking_quality is None or fp.tracking_quality < 0.5:
            return False
        sh = [fp.landmarks.get("left_shoulder"), fp.landmarks.get("right_shoulder")]
        sh = [p for p in sh if p is not None]
        if not sh:
            return False
        cx = sum(p.x for p in sh) / len(sh)
        cy = sum(p.y for p in sh) / len(sh)
        if not crop_roi.contains(cx, cy):
            return False
        ys = [p.y for name, p in fp.landmarks.items() if name in PoseTracker.LEGACY_LANDMARKS]
        return (max(ys) - min(ys)) >= 0.35 * person_roi.height

    def _frame_pose(
        self,
        frame_index: int,
        lms: Any,
        w: int,
        h: int,
        x_off: float = 0.0,
        y_off: float = 0.0,
        source: str = "full_frame",
        roi: Optional[Tuple[int, int, int, int]] = None,
    ) -> FramePose:
        landmarks: Dict[str, LandmarkPoint] = {}
        visibilities: List[float] = []

        for idx, name in self.TRACKED_NAMES.items():
            pt = _get_lm(lms, idx, name, w, h)
            if pt is not None:
                pt = LandmarkPoint(x=pt.x + x_off, y=pt.y + y_off, z=pt.z, visibility=pt.visibility)
                landmarks[name] = pt
                if name in self.LEGACY_LANDMARKS:
                    visibilities.append(pt.visibility)

        body_center = self._hip_midpoint(landmarks)
        le = self._joint_angle(landmarks, "left_shoulder", "left_elbow", "left_wrist")
        re = self._joint_angle(landmarks, "right_shoulder", "right_elbow", "right_wrist")
        lk = self._knee_angle(landmarks, "left")
        rk = self._knee_angle(landmarks, "right")
        lkf = self._knee_flexion(landmarks, "left")
        rkf = self._knee_flexion(landmarks, "right")
        quality = float(np.mean(visibilities)) if visibilities else None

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
            source=source,
            roi=roi,
            left_knee_flexion_deg=lkf,
            right_knee_flexion_deg=rkf,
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
        """Legacy thigh inclination: hip-knee against a downward vertical at the knee.

        This is NOT knee flexion (it ignores the shank). It is kept under the
        existing ``*_knee_angle`` columns and also exposed as
        ``*_thigh_inclination_deg``. Use ``_knee_flexion`` for the joint angle.
        """
        hip = landmarks.get(f"{side}_hip")
        knee = landmarks.get(f"{side}_knee")
        if hip is None or knee is None:
            return None
        if hip.visibility < VISIBILITY_MIN or knee.visibility < VISIBILITY_MIN:
            return None
        # Only the direction of the reference matters, so its length is arbitrary.
        ref = (knee.x, knee.y + 1.0)
        return _angle_deg((hip.x, hip.y), (knee.x, knee.y), ref)

    @staticmethod
    def _knee_flexion(landmarks: Dict[str, LandmarkPoint], side: str) -> Optional[float]:
        """True hip-knee-ankle angle at the knee (180 = straight). None without a visible ankle."""
        return PoseTracker._joint_angle(landmarks, f"{side}_hip", f"{side}_knee", f"{side}_ankle")

    def close(self) -> None:
        self._pose.close()
        if self._roi_pose is not None:
            self._roi_pose.close()

    def get_connections(self) -> List[Tuple[int, int]]:
        return list((self._mp_pose or mp.solutions.pose).POSE_CONNECTIONS)


def summarize_pose_coverage(pose_rows) -> Dict[str, Any]:
    """Pose coverage by source and failure reason, for ``metrics.json``."""
    total = len(pose_rows)
    full = sum(1 for r in pose_rows if r.get("pose_source") == "full_frame")
    roi = sum(1 for r in pose_rows if r.get("pose_source") == "roi")
    reasons: Dict[str, int] = {}
    for r in pose_rows:
        reason = r.get("pose_failure_reason")
        if reason:
            reasons[str(reason)] = reasons.get(str(reason), 0) + 1
    return {
        "pose_frames_total": total,
        "pose_frames_full_frame": full,
        "pose_frames_roi_retry": roi,
        "pose_failure_reasons": reasons,
    }
