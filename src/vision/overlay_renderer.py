"""Draw pose skeleton, session HUD, and annotations on video frames."""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from src.analysis.hud_state import HudSnapshot
from src.vision.hoop_zones import derive_rim_scoring_zone
from src.vision.pose_tracker import FramePose, LandmarkPoint

SKELETON_EDGES: List[Tuple[str, str]] = [
    ("left_shoulder", "right_shoulder"),
    ("left_shoulder", "left_elbow"),
    ("left_elbow", "left_wrist"),
    ("right_shoulder", "right_elbow"),
    ("right_elbow", "right_wrist"),
    ("left_shoulder", "left_hip"),
    ("right_shoulder", "right_hip"),
    ("left_hip", "right_hip"),
    ("left_hip", "left_knee"),
    ("right_hip", "right_knee"),
    ("nose", "left_shoulder"),
    ("nose", "right_shoulder"),
]


class OverlayRenderer:
    """Render pose overlays, persistent session HUD, and optional labels."""

    def draw(
        self,
        frame_bgr: np.ndarray,
        pose: FramePose,
        hud: Optional[HudSnapshot] = None,
        label: Optional[str] = None,
        secondary_label: Optional[str] = None,
        detections: Optional[List[Dict]] = None,
        hoop_box: Optional[Dict[str, float]] = None,
        rim_zone: Optional[Dict[str, float]] = None,
        show_debug_overlays: bool = False,
    ) -> np.ndarray:
        out = frame_bgr.copy()
        if pose.detected and pose.landmarks:
            self._draw_skeleton(out, pose.landmarks)
            if pose.body_center is not None:
                cx, cy = int(pose.body_center[0]), int(pose.body_center[1])
                cv2.circle(out, (cx, cy), 8, (255, 128, 0), -1)
                cv2.circle(out, (cx, cy), 12, (255, 255, 255), 2)

        if hoop_box is not None:
            self._draw_hoop_region(out, hoop_box)
            zone = rim_zone if rim_zone is not None else derive_rim_scoring_zone(hoop_box)
            self._draw_rim_scoring_zone(out, zone)

        if detections:
            self._draw_detections(out, detections)

        if show_debug_overlays and pose.detected and pose.landmarks:
            self._draw_debug_pose_markers(out, pose)

        if hud is not None:
            self._draw_session_hud(out, hud)

        y_offset = 30
        if label:
            cv2.putText(
                out,
                label,
                (10, y_offset),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                2,
                cv2.LINE_AA,
            )
            y_offset += 24

        if secondary_label:
            cv2.putText(
                out,
                secondary_label,
                (10, y_offset),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                (180, 180, 180),
                1,
                cv2.LINE_AA,
            )
        return out

    def _draw_session_hud(self, frame: np.ndarray, hud: HudSnapshot) -> None:
        """Persistent top-right scoreboard drawn on every frame."""
        h, w = frame.shape[:2]
        lines = [
            f"Attempts: {hud.attempts}",
            f"Makes: {hud.makes_display}",
            f"Misses: {hud.misses_display}",
            f"FG%: {hud.fg_pct_display}",
        ]
        if hud.uncertain_display:
            lines.append(hud.uncertain_display)
        lines.append(hud.tracking_label)
        font = cv2.FONT_HERSHEY_SIMPLEX
        scale = 0.55
        thickness = 1
        line_h = 22
        pad = 10
        max_w = max(cv2.getTextSize(line, font, scale, thickness)[0][0] for line in lines)
        box_w = max_w + pad * 2
        box_h = line_h * len(lines) + pad * 2
        x1 = w - box_w - 10
        y1 = 10
        x2 = x1 + box_w
        y2 = y1 + box_h

        overlay = frame.copy()
        cv2.rectangle(overlay, (x1, y1), (x2, y2), (20, 20, 20), -1)
        cv2.addWeighted(overlay, 0.65, frame, 0.35, 0, frame)
        cv2.rectangle(frame, (x1, y1), (x2, y2), (200, 200, 200), 1)

        for i, line in enumerate(lines):
            y = y1 + pad + (i + 1) * line_h - 6
            cv2.putText(
                frame,
                line,
                (x1 + pad, y),
                font,
                scale,
                (255, 255, 255),
                thickness,
                cv2.LINE_AA,
            )

    def _draw_hoop_region(self, frame: np.ndarray, hoop_box: Dict[str, float]) -> None:
        """Broad manual hoop/backboard region in blue."""
        x1, y1 = int(hoop_box["x1"]), int(hoop_box["y1"])
        x2, y2 = int(hoop_box["x2"]), int(hoop_box["y2"])
        color = (255, 140, 0)  # blue in BGR
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        cv2.putText(
            frame,
            "hoop region",
            (x1, max(y1 - 8, 14)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            color,
            1,
            cv2.LINE_AA,
        )

    def _draw_rim_scoring_zone(self, frame: np.ndarray, rim_zone: Dict[str, float]) -> None:
        """Inner rim/scoring zone — dashed green."""
        x1, y1 = int(rim_zone["x1"]), int(rim_zone["y1"])
        x2, y2 = int(rim_zone["x2"]), int(rim_zone["y2"])
        color = (0, 255, 0)
        self._draw_dashed_rect(frame, x1, y1, x2, y2, color, thickness=2, dash=8)
        cv2.putText(
            frame,
            "rim/scoring",
            (x1, max(y1 - 8, 14)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.42,
            color,
            1,
            cv2.LINE_AA,
        )

    def draw_release_corridor(
        self,
        frame: np.ndarray,
        release_pt: Tuple[float, float],
        rim_center: Tuple[float, float],
        half_width: float,
    ) -> None:
        """Draw release-to-rim corridor as translucent band along the segment."""
        ax, ay = int(release_pt[0]), int(release_pt[1])
        bx, by = int(rim_center[0]), int(rim_center[1])
        overlay = frame.copy()
        cv2.line(overlay, (ax, ay), (bx, by), (200, 200, 0), int(half_width * 2))
        cv2.addWeighted(overlay, 0.25, frame, 0.75, 0, frame)
        cv2.line(frame, (ax, ay), (bx, by), (0, 255, 255), 1, cv2.LINE_AA)
        cv2.putText(
            frame,
            "release corridor",
            (min(ax, bx), min(ay, by) - 6),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.38,
            (0, 255, 255),
            1,
            cv2.LINE_AA,
        )

    @staticmethod
    def _draw_dashed_rect(
        frame: np.ndarray,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        color: Tuple[int, int, int],
        thickness: int = 2,
        dash: int = 10,
    ) -> None:
        segments = [
            ((x1, y1), (x2, y1)),
            ((x2, y1), (x2, y2)),
            ((x2, y2), (x1, y2)),
            ((x1, y2), (x1, y1)),
        ]
        for (sx, sy), (ex, ey) in segments:
            length = int(np.hypot(ex - sx, ey - sy))
            if length < 1:
                continue
            dx = (ex - sx) / length
            dy = (ey - sy) / length
            pos = 0
            draw = True
            while pos < length:
                seg = min(dash, length - pos)
                x_start = int(sx + dx * pos)
                y_start = int(sy + dy * pos)
                x_end = int(sx + dx * (pos + seg))
                y_end = int(sy + dy * (pos + seg))
                if draw:
                    cv2.line(frame, (x_start, y_start), (x_end, y_end), color, thickness)
                draw = not draw
                pos += dash

    def _draw_hoop_box(
        self, frame: np.ndarray, hoop_box: Dict[str, float], manual: bool = False
    ) -> None:
        """Legacy alias — draws broad hoop region."""
        self._draw_hoop_region(frame, hoop_box)

    def _draw_debug_pose_markers(self, frame: np.ndarray, pose: FramePose) -> None:
        for side in ("left", "right"):
            wrist = pose.landmarks.get(f"{side}_wrist")
            shoulder = pose.landmarks.get(f"{side}_shoulder")
            if shoulder and shoulder.visibility >= 0.3:
                cv2.circle(frame, (int(shoulder.x), int(shoulder.y)), 5, (255, 0, 255), 1)
            if wrist and wrist.visibility >= 0.3:
                cv2.circle(frame, (int(wrist.x), int(wrist.y)), 6, (0, 255, 255), 1)

    def _draw_detections(self, frame: np.ndarray, detections: List[Dict]) -> None:
        for det in detections:
            x1, y1 = int(det["x1"]), int(det["y1"])
            x2, y2 = int(det["x2"]), int(det["y2"])
            cls = det.get("class_name", "obj")
            color = (0, 165, 255) if cls == "ball" else (255, 100, 0)
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            label = f"{cls} {det.get('confidence', 0):.2f}"
            cv2.putText(
                frame,
                label,
                (x1, max(y1 - 6, 12)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                color,
                1,
                cv2.LINE_AA,
            )

    def _draw_skeleton(self, frame: np.ndarray, landmarks: Dict[str, LandmarkPoint]) -> None:
        for a_name, b_name in SKELETON_EDGES:
            pa, pb = landmarks.get(a_name), landmarks.get(b_name)
            if not pa or not pb:
                continue
            if pa.visibility < 0.3 or pb.visibility < 0.3:
                continue
            cv2.line(
                frame,
                (int(pa.x), int(pa.y)),
                (int(pb.x), int(pb.y)),
                (0, 255, 0),
                2,
            )
        for name, pt in landmarks.items():
            if pt.visibility < 0.3:
                continue
            cv2.circle(frame, (int(pt.x), int(pt.y)), 4, (0, 200, 255), -1)
