"""RF-DETR backend: interface tests with a stub model (no onnxruntime or weights needed)."""

from __future__ import annotations

import json

import numpy as np
import pytest

from src.vision.ball_hoop_detector import (
    BallHoopDetector,
    detect_frame_all,
    load_ball_hoop_detector,
    resolve_session_detection_methods,
)
from src.vision.rfdetr_backend import (
    COCO91_NAMES,
    RFDETRConfig,
    RFDETRDetector,
    nms_per_class,
    resolve_class_names,
    rim_roi,
    square_crop,
)

HOOP = {"x1": 445.0, "y1": 93.0, "x2": 476.0, "y2": 106.0}
W, H = 848, 478


class StubModel:
    """Returns fixed detections; records each call's input size."""

    class_names = ["basketball", "rim", "backboard"]

    def __init__(self, full, roi=None):
        self.full = full
        self.roi = roi or []
        self.calls = []

    def predict(self, bgr, conf_floor):
        self.calls.append(bgr.shape[:2])
        dets = self.full if bgr.shape[:2] == (H, W) else self.roi
        return [dict(d) for d in dets if d["confidence"] >= conf_floor]


def frame(value=0):
    return np.full((H, W, 3), value, np.uint8)


def ball(conf, box):
    return {"class_name": "basketball", "confidence": conf, "box": list(box)}


def test_coco_sports_ball_index():
    assert COCO91_NAMES[37] == "sports ball"
    assert len(COCO91_NAMES) == 91


def test_rim_roi_contains_rim_and_space_below():
    x1, y1, x2, y2 = rim_roi(HOOP, W, H, 6.0, 8.0)
    assert x1 <= HOOP["x1"] and x2 >= HOOP["x2"]
    assert y1 <= HOOP["y1"] and y2 > HOOP["y2"] + 30  # room for the ball under the net
    assert 0 <= x1 < x2 <= W and 0 <= y1 < y2 <= H


def test_rim_roi_clipped_at_frame_edge():
    roi = rim_roi({"x1": 0, "y1": 0, "x2": 20, "y2": 8}, W, H, 6.0, 8.0)
    assert roi[0] == 0 and roi[1] == 0


def test_square_crop_shifts_inside_frame():
    assert square_crop((0, 0, 200, 50), W, H) == (0, 0, 200, 200)
    x1, y1, x2, y2 = square_crop((800, 400, 848, 478), W, H)
    assert x2 == W and y2 == H and x2 - x1 == y2 - y1 == 78
    x1, y1, x2, y2 = square_crop((0, 0, W, 100), W, H)
    assert (x2 - x1, y2 - y1) == (H, H)


def test_rim_roi_bad_box_is_none():
    assert rim_roi({"x1": 1}, W, H, 6, 8) is None


def test_roi_detections_are_mapped_back_to_frame_coordinates():
    model = StubModel(full=[], roi=[ball(0.5, (10, 10, 22, 22))])
    det = RFDETRDetector(model, RFDETRConfig(motion_check=False))
    out = det.detect(frame(), hoop_box=HOOP)
    roi = square_crop(det.last_stats["roi"], W, H)
    assert len(model.calls) == 2
    assert model.calls[1][0] == model.calls[1][1]  # square crop: the ball is not squashed
    assert out[0]["class_name"] == "ball" and out[0]["pass"] == "roi"
    assert out[0]["box"][0] == pytest.approx(roi[0] + 10)
    assert out[0]["box"][1] == pytest.approx(roi[1] + 10)


def test_no_roi_pass_without_hoop():
    model = StubModel(full=[ball(0.9, (100, 100, 112, 112))])
    out = RFDETRDetector(model, RFDETRConfig(motion_check=False)).detect(frame())
    assert len(model.calls) == 1 and len(out) == 1


def test_zone_thresholds_low_near_rim_high_elsewhere():
    near = ball(0.2, (455, 110, 467, 122))  # under the rim
    far = ball(0.2, (100, 300, 112, 312))
    model = StubModel(full=[near, far])
    out = RFDETRDetector(model, RFDETRConfig(motion_check=False, roi_pass=False)).detect(
        frame(), hoop_box=HOOP
    )
    assert [d["zone"] for d in out] == ["rim"]


def test_full_and_roi_duplicates_are_merged():
    model = StubModel(full=[ball(0.6, (455, 110, 467, 122))], roi=[])
    det = RFDETRDetector(model, RFDETRConfig(motion_check=False))
    roi = square_crop(rim_roi(HOOP, W, H, 6.0, 8.0), W, H)
    model.roi = [ball(0.7, (455 - roi[0], 110 - roi[1], 467 - roi[0], 122 - roi[1]))]
    out = det.detect(frame(), hoop_box=HOOP)
    assert len(out) == 1 and out[0]["confidence"] == 0.7


def test_motion_check_drops_static_low_conf_ball_keeps_confident_one():
    static_low = ball(0.4, (100, 300, 112, 312))
    static_high = ball(0.9, (300, 300, 312, 312))
    model = StubModel(full=[static_low, static_high])
    det = RFDETRDetector(model, RFDETRConfig(roi_pass=False))
    first = det.detect(frame())  # no previous frame: nothing dropped
    assert len(first) == 2
    second = det.detect(frame())  # identical frame: no motion anywhere
    assert [d["confidence"] for d in second] == [0.9]
    assert det.last_stats["dropped_static"] == 1


def test_motion_check_keeps_moving_ball():
    model = StubModel(full=[ball(0.4, (100, 300, 112, 312))])
    det = RFDETRDetector(model, RFDETRConfig(roi_pass=False))
    det.detect(frame(0))
    moved = frame(0)
    moved[296:316, 96:116] = 200
    assert len(det.detect(moved)) == 1


def test_classes_normalised_and_unknown_dropped():
    model = StubModel(
        full=[
            {"class_name": "rim", "confidence": 0.8, "box": [445, 93, 476, 106]},
            {"class_name": "backboard", "confidence": 0.8, "box": [420, 40, 500, 110]},
            {"class_name": "person", "confidence": 0.99, "box": [0, 0, 50, 200]},
        ]
    )
    out = RFDETRDetector(model, RFDETRConfig(motion_check=False)).detect(frame())
    assert sorted(d["class_name"] for d in out) == ["backboard", "hoop"]


def test_max_balls_per_frame():
    model = StubModel(full=[ball(0.9 - i * 0.01, (i * 30, 10, i * 30 + 12, 22)) for i in range(6)])
    out = RFDETRDetector(model, RFDETRConfig(motion_check=False, max_balls_per_frame=2)).detect(frame())
    assert len(out) == 2


def test_nms_keeps_other_classes():
    a = {"class_name": "ball", "confidence": 0.9, "box": [0, 0, 10, 10]}
    b = {"class_name": "ball", "confidence": 0.5, "box": [1, 1, 10, 10]}
    c = {"class_name": "hoop", "confidence": 0.5, "box": [0, 0, 10, 10]}
    assert nms_per_class([b, a, c], 0.5) == [a, c]


def test_resolve_class_names(tmp_path):
    model = tmp_path / "m.onnx"
    assert resolve_class_names(model, 91) == list(COCO91_NAMES)
    assert resolve_class_names(model, 4) == ["basketball", "rim", "backboard"]
    (tmp_path / "class_names.json").write_text(json.dumps(["basketball", "rim"]))
    assert resolve_class_names(model, 91) == ["basketball", "rim"]
    (tmp_path / "m.classes.json").write_text(json.dumps({"1": "rim", "0": "ball"}))
    assert resolve_class_names(model, 91) == ["ball", "rim"]


def test_detect_frame_all_with_rfdetr_backend_reports_method_and_skips_hsv():
    model = StubModel(full=[ball(0.9, (100, 300, 112, 312))])
    wrapper = BallHoopDetector(
        model=RFDETRDetector(model, RFDETRConfig(motion_check=False)),
        warning="",
        backend="rfdetr",
    )
    dets, bm, hm = detect_frame_all(
        frame(), 5, 0.1, yolo_detector=wrapper, manual_hoop_box=HOOP, use_orange_fallback=True
    )
    assert bm == "rfdetr" and hm == "manual_config"
    balls = [d for d in dets if d["class_name"] == "ball"]
    assert len(balls) == 1 and balls[0]["frame_index"] == 5 and balls[0]["cx"] == 106
    # The manual hoop reached the detector: a rim-ROI pass ran.
    assert len(model.calls) == 2


def test_session_method_summary_for_rfdetr():
    assert resolve_session_detection_methods({"none", "rfdetr"}, {"rfdetr"}) == ("rfdetr", "rfdetr")
    ball, _ = resolve_session_detection_methods(
        {"rfdetr", "orange_hsv_fallback"}, {"none"}
    )
    assert ball == "rfdetr+orange_hsv_fallback"
    assert resolve_session_detection_methods({"yolo"}, {"yolo"}) == ("yolo", "yolo")


def test_load_missing_onnx_returns_warning(tmp_path):
    det, msg = load_ball_hoop_detector(str(tmp_path / "nope.onnx"))
    assert det is None and "not found" in msg


def test_load_corrupt_onnx_never_raises(tmp_path):
    bad = tmp_path / "bad.onnx"
    bad.write_bytes(b"not a model")
    det, msg = load_ball_hoop_detector(str(bad))
    assert det is None
    assert "RF-DETR" in msg or "onnxruntime" in msg
