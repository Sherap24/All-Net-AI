"""Ball and hoop/rim detection: RF-DETR (ONNX) or YOLO, HSV fallbacks, manual hoop config.

Model backends (chosen by the model file's suffix in ``load_ball_hoop_detector``):

* ``.onnx``  RF-DETR via ONNX Runtime (``src/vision/rfdetr_backend.py``). Apache-2.0,
  the backend meant for shipping. Adds a rim-ROI pass, per-zone thresholds and a
  motion check.
* ``.pt``    Ultralytics YOLO. AGPL-3.0: local research only, never in a shipped app.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import cv2
import numpy as np
import pandas as pd

from src.utils.scalars import xyxy_coords

BALL_CLASS_ALIASES: Set[str] = {
    "ball",
    "basketball",
    "sports ball",
    "sport ball",
}
HOOP_LIKE_ALIASES: Set[str] = {
    "hoop",
    "rim",
    "basket",
    "basketball hoop",
    "basketball net",
    "net",
}
BACKBOARD_ALIASES: Set[str] = {"backboard", "board"}

DETECTION_CSV_COLUMNS = [
    "frame_index",
    "time_sec",
    "class_name",
    "confidence",
    "x1",
    "y1",
    "x2",
    "y2",
    "cx",
    "cy",
    "width",
    "height",
]


@dataclass
class BallHoopDetector:
    """Loaded detector wrapper; model is None when unavailable.

    ``backend`` is ``"rfdetr"`` (model is an ``RFDETRDetector``) or ``"yolo"``.
    It is also the method name recorded in ``ball_detection_method``.
    """

    model: Any
    warning: str
    model_path: Optional[str] = None
    backend: str = "yolo"

    @property
    def available(self) -> bool:
        return self.model is not None


def load_ball_hoop_detector(
    model_path: Optional[str] = None,
) -> Tuple[Optional[BallHoopDetector], str]:
    """
    Load the detector at model_path: ``.onnx`` -> RF-DETR (onnxruntime),
    anything else -> YOLO (ultralytics).

    Returns (detector_or_none, warning_message). Never raises.
    """
    if not model_path:
        return None, "No detector model path provided."

    path = Path(model_path)
    if not path.exists():
        return None, f"Detector model not found at {path}."

    if path.suffix.lower() == ".onnx":
        return _load_rfdetr(path)

    try:
        from ultralytics import YOLO
    except ImportError:
        return None, "ultralytics not installed; YOLO ball/hoop detection unavailable."

    try:
        model = YOLO(str(path))
        return (
            BallHoopDetector(
                model=model,
                warning=f"YOLO model loaded from {path}.",
                model_path=str(path),
            ),
            f"YOLO model loaded from {path}.",
        )
    except Exception as exc:
        return None, f"Failed to load YOLO model: {exc}"


def _load_rfdetr(path: Path) -> Tuple[Optional[BallHoopDetector], str]:
    try:
        import onnxruntime  # noqa: F401
    except ImportError:
        return None, "onnxruntime not installed; RF-DETR detection unavailable (pip install onnxruntime)."
    try:
        from src.vision.rfdetr_backend import load_rfdetr_onnx

        det = load_rfdetr_onnx(path)
    except Exception as exc:  # corrupt file, wrong outputs, ...
        return None, f"Failed to load RF-DETR model: {exc}"
    classes = sorted({_normalize_class_name(c) for c in det.model.class_names} - {"unknown"})
    msg = f"RF-DETR model loaded from {path} (classes: {', '.join(classes) or 'none'})."
    return BallHoopDetector(model=det, warning=msg, model_path=str(path), backend="rfdetr"), msg


# Backward-compatible alias
def load_detector(model_path: Optional[str] = None) -> BallHoopDetector:
    det, warning = load_ball_hoop_detector(model_path)
    if det is not None:
        return det
    return BallHoopDetector(model=None, warning=warning, model_path=model_path)


def _normalize_class_name(raw: str) -> str:
    name = raw.strip().lower()
    if name in BALL_CLASS_ALIASES:
        return "ball"
    if name in HOOP_LIKE_ALIASES:
        return "hoop"
    if name in BACKBOARD_ALIASES:
        return "backboard"
    if name in ("hoop", "rim", "basket", "backboard", "ball", "unknown"):
        return name
    return "unknown"


def _bbox_to_detection(
    frame_index: int,
    time_sec: float,
    class_name: str,
    confidence: float,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
) -> Dict[str, Any]:
    width = x2 - x1
    height = y2 - y1
    return {
        "frame_index": frame_index,
        "time_sec": round(time_sec, 3),
        "class_name": class_name,
        "confidence": round(float(confidence), 4),
        "x1": round(float(x1), 2),
        "y1": round(float(y1), 2),
        "x2": round(float(x2), 2),
        "y2": round(float(y2), 2),
        "cx": round(float(x1 + width / 2.0), 2),
        "cy": round(float(y1 + height / 2.0), 2),
        "width": round(float(width), 2),
        "height": round(float(height), 2),
    }


def detect_ball_and_hoop(
    frame: np.ndarray,
    detector: Optional[BallHoopDetector],
    frame_index: int,
    time_sec: float,
    conf_threshold: float = 0.25,
    hoop_box: Optional[Dict[str, float]] = None,
) -> List[Dict[str, Any]]:
    """Run model ball/hoop detection on one frame. Empty if no model.

    ``hoop_box`` (RF-DETR only) enables the rim-ROI pass and the low
    near-rim ball threshold; ``conf_threshold`` is ignored by RF-DETR, which
    uses its own per-zone thresholds (``RFDETRConfig``).
    """
    if detector is None or not detector.available:
        return []

    if detector.backend == "rfdetr":
        return [
            _bbox_to_detection(frame_index, time_sec, d["class_name"], d["confidence"], *d["box"])
            for d in detector.model.detect(frame, hoop_box=hoop_box)
        ]

    results = detector.model(frame, conf=conf_threshold, verbose=False)
    detections: List[Dict[str, Any]] = []

    for result in results:
        boxes = getattr(result, "boxes", None)
        if boxes is None:
            continue
        names = result.names if hasattr(result, "names") else {}
        for box in boxes:
            conf = float(box.conf[0]) if hasattr(box, "conf") else 0.0
            if conf < conf_threshold:
                continue
            cls_id = int(box.cls[0]) if hasattr(box, "cls") else -1
            raw_name = (
                names.get(cls_id, str(cls_id))
                if isinstance(names, dict)
                else str(cls_id)
            )
            class_name = _normalize_class_name(str(raw_name))
            if class_name == "unknown":
                continue
            xyxy = xyxy_coords(box)
            if xyxy is None:
                continue
            detections.append(
                _bbox_to_detection(
                    frame_index,
                    time_sec,
                    class_name,
                    conf,
                    xyxy[0],
                    xyxy[1],
                    xyxy[2],
                    xyxy[3],
                )
            )

    return detections


ORANGE_BALL_MIN_SCORE = 0.52
ORANGE_BALL_MIN_CIRCULARITY = 0.62
ORANGE_BALL_MIN_MASK_DENSITY = 0.28
AUTO_RIM_MIN_SCORE = 0.58
AUTO_RIM_MIN_MASK_DENSITY = 0.20


def _shoulder_y_from_context(context: Optional[Dict[str, Any]]) -> Optional[float]:
    if not context:
        return None
    sy = context.get("shoulder_y")
    if sy is not None:
        return float(sy)
    left = context.get("left_shoulder_y")
    right = context.get("right_shoulder_y")
    vals = [float(v) for v in (left, right) if v is not None]
    return float(np.mean(vals)) if vals else None


def _roi_bonus(
    cx: float,
    cy: float,
    context: Optional[Dict[str, Any]],
    frame_h: int,
    frame_w: int,
) -> float:
    """Higher score when candidate is in a plausible shot-trajectory region."""
    if not context:
        return 0.0
    bonus = 0.0
    shoulder_y = _shoulder_y_from_context(context)
    if shoulder_y is not None and cy < shoulder_y + frame_h * 0.05:
        bonus += 0.12
    elif shoulder_y is not None and cy >= shoulder_y:
        bonus += 0.08

    if context.get("in_shot_window"):
        bonus += 0.08
        hoop = context.get("hoop_box")
        if hoop is not None:
            hx = (float(hoop["x1"]) + float(hoop["x2"])) / 2.0
            hy = (float(hoop["y1"]) + float(hoop["y2"])) / 2.0
            dist = float(np.hypot(cx - hx, cy - hy))
            max_dist = max(frame_w, frame_h) * 0.55
            bonus += 0.12 * max(0.0, 1.0 - dist / max_dist)

    prev_cx = context.get("prev_ball_cx")
    prev_cy = context.get("prev_ball_cy")
    if prev_cx is not None and prev_cy is not None:
        dist = float(np.hypot(cx - float(prev_cx), cy - float(prev_cy)))
        max_step = max(frame_w, frame_h) * 0.12
        bonus += 0.15 * max(0.0, 1.0 - dist / max_step)
    return min(0.35, bonus)


def detect_orange_ball_fallback(
    frame: np.ndarray,
    frame_index: int,
    time_sec: float,
    context: Optional[Dict[str, Any]] = None,
    min_score: float = ORANGE_BALL_MIN_SCORE,
) -> Optional[Dict[str, Any]]:
    """
    Prototype orange-ball detector using HSV color thresholding with filtering.

    Returns the best candidate only when composite score exceeds ``min_score``.
    Prefer no detection over a weak false positive.
    """
    h, w = frame.shape[:2]
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

    lower = np.array([5, 100, 100], dtype=np.uint8)
    upper = np.array([25, 255, 255], dtype=np.uint8)
    mask = cv2.inRange(hsv, lower, upper)
    mask = cv2.erode(mask, None, iterations=1)
    mask = cv2.dilate(mask, None, iterations=2)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None

    frame_area = h * w
    min_area = frame_area * 0.0002
    max_area = frame_area * 0.012
    floor_y = h * 0.88
    shoulder_y = _shoulder_y_from_context(context)
    prev_cy = context.get("prev_ball_cy") if context else None
    allow_floor = (
        prev_cy is not None
        and float(prev_cy) >= floor_y - h * 0.04
        and context is not None
        and context.get("in_shot_window")
    )

    best: Optional[Dict[str, Any]] = None
    best_score = 0.0

    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < min_area or area > max_area:
            continue
        perimeter = cv2.arcLength(cnt, True)
        if perimeter < 1e-6:
            continue
        circularity = 4.0 * np.pi * area / (perimeter * perimeter)
        if circularity < ORANGE_BALL_MIN_CIRCULARITY:
            continue

        x, y, bw, bh = cv2.boundingRect(cnt)
        if bw < 6 or bh < 6:
            continue
        edge_margin = max(2, int(round(min(w, h) * 0.006)))
        if (
            x <= edge_margin
            or y <= edge_margin
            or x + bw >= w - edge_margin
            or y + bh >= h - edge_margin
        ):
            continue
        aspect = bw / max(bh, 1)
        if aspect < 0.72 or aspect > 1.38:
            continue
        if bw > w * 0.12 or bh > h * 0.12:
            continue
        if bw > bh * 2.2 or bh > bw * 2.2:
            continue

        cx = x + bw / 2.0
        cy = y + bh / 2.0
        if cy >= floor_y and not allow_floor:
            continue

        roi = mask[y : y + bh, x : x + bw]
        mask_density = float(np.count_nonzero(roi)) / max(roi.size, 1)
        if mask_density < ORANGE_BALL_MIN_MASK_DENSITY:
            continue

        ideal_area = frame_area * 0.0018
        size_score = float(np.exp(-abs(np.log((area + 1) / (ideal_area + 1)))))
        circ_score = min(1.0, (circularity - ORANGE_BALL_MIN_CIRCULARITY) / 0.35)
        density_score = min(1.0, (mask_density - ORANGE_BALL_MIN_MASK_DENSITY) / 0.45)
        motion_score = _roi_bonus(cx, cy, context, h, w)

        score = (
            circ_score * 0.32
            + density_score * 0.28
            + size_score * 0.22
            + motion_score * 0.18
        )
        if score < min_score:
            continue
        if score > best_score:
            best_score = score
            best = _bbox_to_detection(
                frame_index,
                time_sec,
                "ball",
                min(0.95, score),
                float(x),
                float(y),
                float(x + bw),
                float(y + bh),
            )

    return best


def detect_backboard_fallback(
    frame: np.ndarray,
    frame_index: int,
    time_sec: float,
) -> Optional[Dict[str, Any]]:
    """
    Weak backboard-like rectangle detector. Unstable — use manual hoop box when possible.
    """
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blur, 50, 150)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    h, w = frame.shape[:2]
    frame_area = h * w
    best: Optional[Dict[str, Any]] = None
    best_score = 0.0

    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < frame_area * 0.002 or area > frame_area * 0.15:
            continue
        approx = cv2.approxPolyDP(cnt, 0.02 * cv2.arcLength(cnt, True), True)
        if len(approx) < 4 or len(approx) > 6:
            continue
        x, y, bw, bh = cv2.boundingRect(cnt)
        aspect = bw / max(bh, 1)
        if aspect < 1.2 or aspect > 3.5:
            continue
        if y > h * 0.55:
            continue
        rect_area = bw * bh
        extent = area / max(rect_area, 1)
        if extent < 0.5:
            continue
        score = float(min(0.5, extent * 0.5))
        if score > best_score:
            best_score = score
            best = _bbox_to_detection(
                frame_index,
                time_sec,
                "backboard",
                score,
                float(x),
                float(y),
                float(x + bw),
                float(y + bh),
            )

    return best


def _clip_box(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    frame_w: int,
    frame_h: int,
) -> Optional[Tuple[float, float, float, float]]:
    x1 = max(0.0, min(float(frame_w - 1), x1))
    y1 = max(0.0, min(float(frame_h - 1), y1))
    x2 = max(0.0, min(float(frame_w - 1), x2))
    y2 = max(0.0, min(float(frame_h - 1), y2))
    if x2 <= x1 or y2 <= y1:
        return None
    return x1, y1, x2, y2


def _expand_rim_line_to_hoop_box(
    x: float,
    y: float,
    width: float,
    height: float,
    frame_w: int,
    frame_h: int,
) -> Optional[Tuple[float, float, float, float]]:
    """
    Convert a visible rim-line candidate into the broad hoop box expected downstream.

    The make/miss code derives an inner scoring zone from a broad hoop region, so
    this expansion keeps the existing contract while the visual cue is rim-like.
    """
    rim_w = max(float(width), 1.0)
    rim_h = max(float(height), frame_h * 0.012)
    cx = float(x) + rim_w / 2.0
    cy = float(y) + rim_h / 2.0

    hoop_w = max(rim_w / 0.44, rim_w + frame_w * 0.035)
    hoop_h = max(hoop_w * 0.72, rim_h / 0.20, frame_h * 0.09)
    hoop_w = min(hoop_w, frame_w * 0.38)
    hoop_h = min(hoop_h, frame_h * 0.30)

    x1 = cx - hoop_w / 2.0
    x2 = cx + hoop_w / 2.0
    y1 = cy - hoop_h * 0.43
    y2 = y1 + hoop_h
    return _clip_box(x1, y1, x2, y2, frame_w, frame_h)


def _rim_color_mask(frame: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    orange = cv2.inRange(
        hsv,
        np.array([3, 80, 70], dtype=np.uint8),
        np.array([28, 255, 255], dtype=np.uint8),
    )
    red_low = cv2.inRange(
        hsv,
        np.array([0, 70, 60], dtype=np.uint8),
        np.array([8, 255, 255], dtype=np.uint8),
    )
    red_high = cv2.inRange(
        hsv,
        np.array([170, 70, 60], dtype=np.uint8),
        np.array([180, 255, 255], dtype=np.uint8),
    )
    mask = cv2.bitwise_or(orange, cv2.bitwise_or(red_low, red_high))
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 3))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    return mask


def detect_rim_fallback(
    frame: np.ndarray,
    frame_index: int,
    time_sec: float,
    context: Optional[Dict[str, Any]] = None,
    min_score: float = AUTO_RIM_MIN_SCORE,
) -> Optional[Dict[str, Any]]:
    """
    Conservative colored-rim detector for controlled footage without a YOLO model.

    It looks for a horizontal orange/red rim-like contour in the upper/mid frame
    and returns a broad hoop-region detection only when the composite score is
    strong enough. Prefer no detection over a plausible-but-weak false positive.
    """
    frame_h, frame_w = frame.shape[:2]
    mask = _rim_color_mask(frame)
    shoulder_y = _shoulder_y_from_context(context)
    upper_limit = int(frame_h * 0.45)
    if shoulder_y is not None:
        upper_limit = min(upper_limit, int(shoulder_y + frame_h * 0.04))
    mask[upper_limit:, :] = 0

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None

    frame_area = frame_h * frame_w
    min_w = max(18.0, frame_w * 0.035)
    max_w = frame_w * 0.15
    min_h = max(3.0, frame_h * 0.006)
    max_h = frame_h * 0.075
    best: Optional[Dict[str, Any]] = None
    best_score = 0.0

    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < frame_area * 0.000025 or area > frame_area * 0.008:
            continue
        x, y, bw, bh = cv2.boundingRect(cnt)
        if bw < min_w or bw > max_w or bh < min_h or bh > max_h:
            continue
        cy = y + bh / 2.0
        if cy < frame_h * 0.04 or cy > upper_limit:
            continue
        if shoulder_y is not None and cy > shoulder_y + frame_h * 0.02:
            continue
        aspect = bw / max(bh, 1)
        if aspect < 2.4 or aspect > 8.5:
            continue

        roi = mask[y : y + bh, x : x + bw]
        mask_density = float(np.count_nonzero(roi)) / max(roi.size, 1)
        if mask_density < AUTO_RIM_MIN_MASK_DENSITY:
            continue

        rect_area = max(float(bw * bh), 1.0)
        extent = min(1.0, area / rect_area)
        aspect_score = float(np.exp(-abs(np.log(aspect / 4.0))))
        density_score = min(1.0, mask_density / 0.48)
        width_target = max(frame_w * 0.08, 1.0)
        width_score = float(np.exp(-abs(np.log((bw + 1.0) / (width_target + 1.0)))))
        position_score = 1.0 - min(1.0, abs((cy / frame_h) - 0.32) / 0.42)
        context_score = 0.0
        if shoulder_y is not None:
            context_score = min(1.0, max(0.0, (shoulder_y - cy) / (frame_h * 0.22)))

        score = (
            aspect_score * 0.30
            + density_score * 0.27
            + width_score * 0.20
            + extent * 0.10
            + position_score * 0.08
            + context_score * 0.05
        )
        if score < min_score or score <= best_score:
            continue

        hoop_box = _expand_rim_line_to_hoop_box(
            float(x), float(y), float(bw), float(bh), frame_w, frame_h
        )
        if hoop_box is None:
            continue
        if (
            hoop_box[0] <= 1.0
            or hoop_box[1] <= 1.0
            or hoop_box[2] >= frame_w - 2.0
            or hoop_box[3] >= frame_h - 2.0
        ):
            continue
        best_score = score
        best = _bbox_to_detection(
            frame_index,
            time_sec,
            "hoop",
            min(0.88, score),
            hoop_box[0],
            hoop_box[1],
            hoop_box[2],
            hoop_box[3],
        )

    return best


def manual_hoop_detection(
    manual_box: Dict[str, float],
    frame_index: int,
    time_sec: float,
    confidence: float = 0.75,
) -> Dict[str, Any]:
    """Synthetic hoop detection from a manually configured box."""
    return _bbox_to_detection(
        frame_index,
        time_sec,
        "hoop",
        confidence,
        float(manual_box["x1"]),
        float(manual_box["y1"]),
        float(manual_box["x2"]),
        float(manual_box["y2"]),
    )


def detect_frame_all(
    frame: np.ndarray,
    frame_index: int,
    time_sec: float,
    yolo_detector: Optional[BallHoopDetector] = None,
    conf_threshold: float = 0.25,
    use_orange_fallback: bool = True,
    manual_hoop_box: Optional[Dict[str, float]] = None,
    use_auto_rim_fallback: bool = True,
    use_backboard_fallback: bool = False,
    ball_context: Optional[Dict[str, Any]] = None,
) -> Tuple[List[Dict[str, Any]], str, str]:
    """
    Detect ball and hoop for one frame using the model (RF-DETR or YOLO) + fallbacks.

    Returns (detections, ball_method_note, hoop_method_note) for session tracking.
    ball_method / hoop_method values: rfdetr, yolo, orange_hsv_fallback,
    manual_config, auto_rim_fallback, backboard_fallback, none.
    (``yolo_detector`` keeps its old name for compatibility; it holds any backend.)
    """
    detections: List[Dict[str, Any]] = []
    ball_method = "none"
    hoop_method = "none"

    ctx = dict(ball_context) if ball_context else {}
    if manual_hoop_box is not None:
        ctx.setdefault("hoop_box", manual_hoop_box)

    model_method = "none"
    if yolo_detector is not None and yolo_detector.available:
        model_method = yolo_detector.backend
        detections.extend(
            detect_ball_and_hoop(
                frame,
                yolo_detector,
                frame_index,
                time_sec,
                conf_threshold,
                hoop_box=ctx.get("hoop_box"),
            )
        )
        if any(d["class_name"] == "ball" for d in detections):
            ball_method = model_method
        if any(d["class_name"] in ("hoop", "rim", "basket") for d in detections):
            hoop_method = model_method

    has_ball = any(d["class_name"] == "ball" for d in detections)
    if use_orange_fallback and not has_ball:
        orange = detect_orange_ball_fallback(frame, frame_index, time_sec, context=ctx)
        if orange is not None:
            detections.append(orange)
            ball_method = (
                "orange_hsv_fallback" if ball_method == "none" else f"{ball_method}+orange_hsv_fallback"
            )

    has_hoop_like = any(
        d["class_name"] in ("hoop", "rim", "basket", "backboard") for d in detections
    )
    if manual_hoop_box is not None:
        detections.append(manual_hoop_detection(manual_hoop_box, frame_index, time_sec))
        hoop_method = "manual_config"
    elif not has_hoop_like and use_auto_rim_fallback:
        rim = detect_rim_fallback(frame, frame_index, time_sec, context=ctx)
        if rim is not None:
            detections.append(rim)
            hoop_method = "auto_rim_fallback"
    elif not has_hoop_like and use_backboard_fallback:
        bb = detect_backboard_fallback(frame, frame_index, time_sec)
        if bb is not None:
            detections.append(bb)
            hoop_method = "backboard_fallback"

    return detections, ball_method, hoop_method


def save_ball_hoop_detections(
    detections: List[Dict[str, Any]],
    output_path: Path,
) -> Path:
    """Save ball_hoop_detections.csv; empty file with headers if no detections."""
    output_path = Path(output_path)
    if detections:
        df = pd.DataFrame(detections)
        for col in DETECTION_CSV_COLUMNS:
            if col not in df.columns:
                df[col] = np.nan
        df = df[DETECTION_CSV_COLUMNS]
    else:
        df = pd.DataFrame(columns=DETECTION_CSV_COLUMNS)
    df.to_csv(output_path, index=False)
    return output_path


def detections_to_csv_rows(
    detections: List[Dict[str, Any]],
    fps: float,
) -> List[Dict[str, Any]]:
    """Ensure time_sec is set on each detection row."""
    rows: List[Dict[str, Any]] = []
    for det in detections:
        fi = int(det["frame_index"])
        time_sec = det.get("time_sec")
        if time_sec is None:
            time_sec = fi / fps if fps > 0 else 0.0
        rows.append({**det, "time_sec": round(float(time_sec), 3)})
    return rows


def resolve_session_detection_methods(
    ball_methods_seen: Set[str],
    hoop_methods_seen: Set[str],
) -> Tuple[str, str]:
    """Summarize which detection methods were used in a session."""
    ball_methods_seen.discard("none")
    hoop_methods_seen.discard("none")

    models = {"yolo", "rfdetr"}
    if not ball_methods_seen:
        ball = "none"
    elif len(ball_methods_seen) == 1 and ball_methods_seen <= models:
        ball = next(iter(ball_methods_seen))
    elif any("orange_hsv_fallback" in m for m in ball_methods_seen):
        if ball_methods_seen <= {"orange_hsv_fallback"}:
            ball = "orange_hsv_fallback"
        else:
            used = sorted({m.split("+")[0] for m in ball_methods_seen} & models) or ["model"]
            ball = f"{'+'.join(used)}+orange_hsv_fallback"
    else:
        ball = "+".join(sorted(ball_methods_seen))

    if not hoop_methods_seen:
        hoop = "none"
    elif "manual_config" in hoop_methods_seen:
        hoop = "manual_config"
    elif len(hoop_methods_seen) == 1 and hoop_methods_seen <= {"yolo", "rfdetr"}:
        hoop = next(iter(hoop_methods_seen))
    elif "auto_rim_fallback" in hoop_methods_seen:
        hoop = (
            "auto_rim_fallback"
            if hoop_methods_seen <= {"auto_rim_fallback"}
            else "+".join(sorted(hoop_methods_seen))
        )
    elif "backboard_fallback" in hoop_methods_seen:
        hoop = "backboard_fallback"
    else:
        hoop = "+".join(sorted(hoop_methods_seen))

    return ball, hoop
