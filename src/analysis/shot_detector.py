"""Rule-based shot-motion candidate detection and grouping from pose landmarks."""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Any, Dict, List, Optional, Tuple

from src.analysis.body_scale import scale_px, torso_length_px
from src.vision.pose_tracker import FramePose, VISIBILITY_MIN


# What an attempt rests on: arm motion only, or the ball seen at the rim.
ATTEMPT_SOURCE_POSE = "pose"
ATTEMPT_SOURCE_BALL = "ball_at_rim"


def _round_or_none(value: Optional[float], ndigits: int) -> Optional[float]:
    return round(value, ndigits) if value is not None else None


@dataclass
class ShotCandidate:
    """Frame-level shot-motion candidate from pose heuristics."""

    frame_index: int
    side: str  # "left" or "right"
    confidence: float
    wrist_above_shoulder: bool
    upward_wrist_motion: bool
    arm_extended: bool
    elbow_angle: Optional[float] = None
    notes: str = ""
    # Which pixel-threshold basis the rules used: "torso_scaled" or "px_fallback".
    threshold_basis: str = "px_fallback"
    torso_length_px: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "frame_index": self.frame_index,
            "side": self.side,
            "confidence": round(self.confidence, 4),
            "wrist_above_shoulder": int(self.wrist_above_shoulder),
            "upward_wrist_motion": int(self.upward_wrist_motion),
            "arm_extended": int(self.arm_extended),
            "elbow_angle_deg": (
                round(self.elbow_angle, 2) if self.elbow_angle is not None else None
            ),
            "notes": self.notes,
            "threshold_basis": self.threshold_basis,
            "torso_length_px": (
                round(self.torso_length_px, 2) if self.torso_length_px is not None else None
            ),
        }


@dataclass
class GroupedShotAttempt:
    """One shot attempt, from pose candidates or from the ball reaching the rim."""

    shot_id: int
    start_frame: int
    peak_frame: int
    end_frame: int
    # None when fps is unknown; frame indices remain the source of truth.
    start_time_sec: Optional[float]
    end_time_sec: Optional[float]
    duration_sec: Optional[float]
    shooting_side: str
    # None when a ball-first attempt has no supporting pose candidate.
    max_confidence: Optional[float]
    average_confidence: Optional[float]
    max_elbow_angle: Optional[float]
    upward_wrist_motion: bool
    arm_extended: bool
    candidate_count: int
    notes: str = ""
    attempt_source: str = ATTEMPT_SOURCE_POSE
    release_source: str = "pose_peak"
    # First frame the ball was seen above the rim; None for pose attempts.
    rim_frame: Optional[int] = None
    # Ball centre at the release frame, for ball-first attempts.
    release_ball_x: Optional[float] = None
    release_ball_y: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "shot_id": self.shot_id,
            "start_frame": self.start_frame,
            "peak_frame": self.peak_frame,
            "end_frame": self.end_frame,
            "start_time_sec": _round_or_none(self.start_time_sec, 3),
            "end_time_sec": _round_or_none(self.end_time_sec, 3),
            "duration_sec": _round_or_none(self.duration_sec, 3),
            "shooting_side": self.shooting_side,
            "max_confidence": _round_or_none(self.max_confidence, 4),
            "average_confidence": _round_or_none(self.average_confidence, 4),
            "max_elbow_angle_deg": (
                round(self.max_elbow_angle, 2)
                if self.max_elbow_angle is not None
                else None
            ),
            "upward_wrist_motion": int(self.upward_wrist_motion),
            "arm_extended": int(self.arm_extended),
            "candidate_count": self.candidate_count,
            "notes": self.notes,
            "attempt_source": self.attempt_source,
            "release_source": self.release_source,
            "rim_frame": self.rim_frame,
            "release_ball_x": _round_or_none(self.release_ball_x, 2),
            "release_ball_y": _round_or_none(self.release_ball_y, 2),
        }


def group_shot_candidates(
    candidates: List[ShotCandidate],
    fps: float,
    cooldown_sec: float = 1.0,
) -> List[GroupedShotAttempt]:
    """
    Merge frame-level shot-motion candidates into estimated shot attempts.

    Candidates within ``cooldown_sec`` of each other (by frame_index gap) belong
    to the same grouped shot event.
    """
    if not candidates:
        return []

    sorted_cands = sorted(candidates, key=lambda c: (c.frame_index, -c.confidence))
    cooldown_frames = max(1, int(round(cooldown_sec * fps)))

    groups: List[List[ShotCandidate]] = []
    current_group: List[ShotCandidate] = [sorted_cands[0]]

    for cand in sorted_cands[1:]:
        if cand.frame_index - current_group[-1].frame_index > cooldown_frames:
            groups.append(current_group)
            current_group = [cand]
        else:
            current_group.append(cand)
    groups.append(current_group)

    grouped: List[GroupedShotAttempt] = []
    for shot_id, group in enumerate(groups, start=1):
        start_frame = group[0].frame_index
        end_frame = group[-1].frame_index
        peak = max(group, key=lambda c: (c.confidence, -c.frame_index))

        elbow_angles = [c.elbow_angle for c in group if c.elbow_angle is not None]
        max_elbow = max(elbow_angles) if elbow_angles else None

        start_time = start_frame / fps if fps > 0 else None
        end_time = end_frame / fps if fps > 0 else None

        grouped.append(
            GroupedShotAttempt(
                shot_id=shot_id,
                start_frame=start_frame,
                peak_frame=peak.frame_index,
                end_frame=end_frame,
                start_time_sec=start_time,
                end_time_sec=end_time,
                duration_sec=(
                    end_time - start_time if start_time is not None and end_time is not None else None
                ),
                shooting_side=peak.side,
                max_confidence=peak.confidence,
                average_confidence=sum(c.confidence for c in group) / len(group),
                max_elbow_angle=max_elbow,
                upward_wrist_motion=any(c.upward_wrist_motion for c in group),
                arm_extended=any(c.arm_extended for c in group),
                candidate_count=len(group),
                notes=(
                    f"pose-based heuristic; {len(group)} candidate frame(s) "
                    f"merged with {cooldown_sec:.2f}s cooldown"
                ),
            )
        )

    return grouped


class ShotDetector:
    """
    Transparent heuristics for shot-motion candidate detection.
    Not a trained classifier — explainable rules only.
    """

    WRIST_HISTORY = 5
    # Upward wrist motion is measured over at most this many consecutive video
    # frames. Entries older than that are dropped, so a wrist position seen
    # before a pose gap (seconds earlier) can never pair with a new one.
    WRIST_HISTORY_MAX_SPAN_FRAMES = WRIST_HISTORY
    ELBOW_EXTENSION_DEG = 150.0  # straighter arm ≈ higher angle at elbow
    # The pixel values below are what each rule uses at REFERENCE_TORSO_PX (see
    # body_scale) and scale with the player's torso length. They apply unscaled
    # only when no torso length is available, and the candidate records which.
    UPWARD_DY_THRESHOLD = -8.0  # pixels; negative y is up in image coords
    WRIST_ABOVE_SHOULDER_PX = 5.0
    HEAD_FALLBACK_ABOVE_SHOULDER_PX = 30.0
    WRIST_NEAR_HEAD_MARGIN_PX = 20.0
    # Torso length is the median of recent frames so single noisy landmarks do
    # not swing the thresholds.
    TORSO_HISTORY_FRAMES = 15

    def __init__(self):
        self._wrist_history: Dict[str, List[Tuple[int, float]]] = {
            "left": [],
            "right": [],
        }
        self._torso_history: List[Tuple[int, float]] = []
        self._torso_px: Optional[float] = None
        self._candidates: List[ShotCandidate] = []

    @property
    def candidates(self) -> List[ShotCandidate]:
        return list(self._candidates)

    def _update_torso(self, pose: FramePose) -> None:
        lm = pose.landmarks
        names = ("left_shoulder", "right_shoulder", "left_hip", "right_hip")
        pts = [lm.get(n) for n in names]
        if all(p is not None and p.visibility >= VISIBILITY_MIN for p in pts):
            length = torso_length_px(*[(p.x, p.y) for p in pts])
            if length is not None:
                self._torso_history.append((pose.frame_index, length))
        floor = pose.frame_index - self.TORSO_HISTORY_FRAMES
        self._torso_history = [(f, v) for f, v in self._torso_history if f > floor]
        self._torso_px = (
            float(median(v for _, v in self._torso_history)) if self._torso_history else None
        )

    def update(self, pose: FramePose) -> Optional[ShotCandidate]:
        if not pose.detected:
            return None

        self._update_torso(pose)
        detected: Optional[ShotCandidate] = None
        for side in ("left", "right"):
            maybe = self._evaluate_side(pose, side)
            if maybe is not None:
                detected = maybe
        return detected

    def _evaluate_side(self, pose: FramePose, side: str) -> Optional[ShotCandidate]:
        wrist = pose.landmarks.get(f"{side}_wrist")
        shoulder = pose.landmarks.get(f"{side}_shoulder")
        elbow = pose.landmarks.get(f"{side}_elbow")
        nose = pose.landmarks.get("nose")

        if wrist is None or shoulder is None:
            return None

        vis_scores = [wrist.visibility, shoulder.visibility]
        if elbow:
            vis_scores.append(elbow.visibility)
        if nose:
            vis_scores.append(nose.visibility)
        visibility_conf = sum(v for v in vis_scores if v >= VISIBILITY_MIN) / len(vis_scores)

        if visibility_conf < 0.4:
            return None

        above_px, basis = scale_px(self.WRIST_ABOVE_SHOULDER_PX, self._torso_px)
        head_fallback_px, _ = scale_px(self.HEAD_FALLBACK_ABOVE_SHOULDER_PX, self._torso_px)
        near_head_px, _ = scale_px(self.WRIST_NEAR_HEAD_MARGIN_PX, self._torso_px)
        upward_dy_px, _ = scale_px(self.UPWARD_DY_THRESHOLD, self._torso_px)

        head_y = (
            nose.y if nose and nose.visibility >= VISIBILITY_MIN else shoulder.y - head_fallback_px
        )
        wrist_above_shoulder = wrist.y < shoulder.y - above_px
        wrist_near_head = wrist.y < head_y + near_head_px

        hist = self._wrist_history[side]
        oldest_allowed = pose.frame_index - (self.WRIST_HISTORY_MAX_SPAN_FRAMES - 1)
        hist[:] = [(f, y) for f, y in hist if f >= oldest_allowed]
        hist.append((pose.frame_index, wrist.y))
        if len(hist) > self.WRIST_HISTORY:
            hist.pop(0)
        upward = False
        if len(hist) >= 2:
            dy = hist[-1][1] - hist[0][1]
            upward = dy <= upward_dy_px

        elbow_angle = (
            pose.left_elbow_angle if side == "left" else pose.right_elbow_angle
        )
        arm_extended = elbow_angle is not None and elbow_angle >= self.ELBOW_EXTENSION_DEG

        rule_score = sum(
            [
                0.35 if wrist_above_shoulder else 0.0,
                0.20 if wrist_near_head else 0.0,
                0.25 if upward else 0.0,
                0.20 if arm_extended else 0.0,
            ]
        )
        confidence = min(1.0, rule_score * visibility_conf)

        rules_met = sum([wrist_above_shoulder, upward, arm_extended])
        if rules_met < 2 or confidence < 0.45:
            return None

        if elbow_angle is not None:
            notes = (
                f"shot-motion candidate; visibility={visibility_conf:.2f}, "
                f"elbow={elbow_angle:.1f}"
            )
        else:
            notes = f"shot-motion candidate; visibility={visibility_conf:.2f}"

        candidate = ShotCandidate(
            frame_index=pose.frame_index,
            side=side,
            confidence=confidence,
            wrist_above_shoulder=wrist_above_shoulder,
            upward_wrist_motion=upward,
            arm_extended=arm_extended,
            elbow_angle=elbow_angle,
            notes=notes,
            threshold_basis=basis,
            torso_length_px=self._torso_px,
        )
        self._candidates.append(candidate)
        return candidate
