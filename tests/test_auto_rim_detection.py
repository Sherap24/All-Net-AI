import cv2
import numpy as np

from src.vision.ball_hoop_detector import (
    detect_orange_ball_fallback,
    detect_frame_all,
    detect_rim_fallback,
    resolve_session_detection_methods,
)


def test_detect_rim_fallback_finds_synthetic_colored_rim():
    frame = np.zeros((360, 640, 3), dtype=np.uint8)
    cv2.ellipse(frame, (430, 120), (38, 9), 0, 0, 360, (0, 90, 255), 4)

    det = detect_rim_fallback(frame, frame_index=12, time_sec=0.4)

    assert det is not None
    assert det["class_name"] == "hoop"
    assert det["confidence"] >= 0.58
    assert det["x1"] < 430 < det["x2"]
    assert det["y1"] < 120 < det["y2"]


def test_detect_rim_fallback_rejects_round_orange_ball():
    frame = np.zeros((360, 640, 3), dtype=np.uint8)
    cv2.circle(frame, (430, 120), 18, (0, 140, 255), -1)

    det = detect_rim_fallback(frame, frame_index=5, time_sec=0.2)

    assert det is None


def test_orange_ball_fallback_rejects_frame_edge_blob():
    frame = np.zeros((360, 640, 3), dtype=np.uint8)
    cv2.circle(frame, (15, 14), 15, (0, 140, 255), -1)

    det = detect_orange_ball_fallback(frame, frame_index=10, time_sec=0.33)

    assert det is None


def test_detect_frame_all_uses_auto_rim_fallback_when_manual_is_absent():
    frame = np.zeros((360, 640, 3), dtype=np.uint8)
    cv2.ellipse(frame, (420, 130), (42, 10), 0, 0, 360, (0, 80, 255), 4)

    detections, _, hoop_method = detect_frame_all(
        frame,
        frame_index=1,
        time_sec=0.0,
        use_orange_fallback=False,
        manual_hoop_box=None,
        use_auto_rim_fallback=True,
    )

    assert hoop_method == "auto_rim_fallback"
    assert any(det["class_name"] == "hoop" for det in detections)


def test_resolve_session_detection_methods_reports_auto_rim_fallback():
    _, hoop = resolve_session_detection_methods(
        {"none", "orange_hsv_fallback"},
        {"none", "auto_rim_fallback"},
    )

    assert hoop == "auto_rim_fallback"
