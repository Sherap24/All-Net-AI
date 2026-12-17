"""RF-DETR ball / rim / backboard detector, run with ONNX Runtime on CPU.

This is the Phase 3 detector backend. It loads the ``.onnx`` file produced by
``training/train_rfdetr_kaggle.ipynb`` (or any RF-DETR ONNX export) and adds the
three inference steps from the roadmap on top of the raw model:

1. **Full-frame pass** at the model's input size.
2. **Rim-ROI pass**: when the hoop location is known, a full-resolution crop
   around it (about 6 rim widths wide by 8 rim heights tall, plus margin) is run
   through the model as well. A 12-18 px ball shrinks to 6-9 px in a full 1920 px
   frame resized to 576-640 px; the crop keeps it at native size or larger.
3. **Per-zone thresholds** (lower near the rim, higher elsewhere) and an optional
   **motion check** that drops low-confidence ball boxes on pixels that did not
   change since the previous frame (static orange objects, floor paint).

No torch or rfdetr install is needed at runtime: only ``onnxruntime``.

Class names
-----------
Read from, in order: ``<model>.classes.json``, ``class_names.json`` next to the
model (the training notebook writes this), or the COCO-91 list when the model
has 91+ logits and no class file exists (the stock COCO RF-DETR checkpoint,
whose ``sports ball`` class works as a zero-shot ball detector). Names are
normalised by ``ball_hoop_detector._normalize_class_name`` downstream, so
``basketball`` -> ``ball`` and ``rim`` -> ``hoop``.

Licensing: only RF-DETR Small / Medium (Apache-2.0) are allowed in a shipped
product (see training/DATASETS.txt).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)

# Index = COCO category id (RF-DETR COCO checkpoints emit 91 logits + no-object).
COCO91_NAMES: Tuple[str, ...] = (
    "N/A", "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck",
    "boat", "traffic light", "fire hydrant", "N/A", "stop sign", "parking meter", "bench",
    "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe",
    "N/A", "backpack", "umbrella", "N/A", "N/A", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove",
    "skateboard", "surfboard", "tennis racket", "bottle", "N/A", "wine glass", "cup",
    "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange", "broccoli",
    "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch", "potted plant", "bed",
    "N/A", "dining table", "N/A", "N/A", "toilet", "N/A", "tv", "laptop", "mouse",
    "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
    "refrigerator", "N/A", "book", "clock", "vase", "scissors", "teddy bear", "hair drier",
    "toothbrush",
)
DEFAULT_TRAINED_CLASSES: Tuple[str, ...] = ("basketball", "rim", "backboard")

BALL_NAMES = {"basketball", "ball", "sports ball", "sport ball"}


@dataclass
class RFDETRConfig:
    """Thresholds and switches for :class:`RFDETRDetector`."""

    # Ball confidence inside the rim zone and elsewhere (roadmap: low near rim).
    ball_conf_near_rim: float = 0.15
    ball_conf_elsewhere: float = 0.35
    hoop_conf: float = 0.35
    # Rim zone used for the low threshold and the ROI crop, in rim widths / heights.
    roi_widths: float = 6.0
    roi_heights: float = 8.0
    roi_pass: bool = True
    # Motion check: a ball box below ``motion_keep_conf`` needs at least
    # ``motion_min_fraction`` of its pixels changed since the previous frame.
    motion_check: bool = True
    motion_diff_threshold: int = 18
    motion_min_fraction: float = 0.08
    motion_keep_conf: float = 0.6
    max_balls_per_frame: int = 3
    nms_iou: float = 0.5
    threads: Optional[int] = None


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -88, 88)))


def iou_xyxy(a: Sequence[float], b: Sequence[float]) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    if inter <= 0:
        return 0.0
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def nms_per_class(dets: List[Dict[str, Any]], iou_thr: float) -> List[Dict[str, Any]]:
    """Greedy per-class NMS; DETR rarely needs it, but merging two passes does."""
    kept: List[Dict[str, Any]] = []
    for det in sorted(dets, key=lambda d: d["confidence"], reverse=True):
        if all(
            k["class_name"] != det["class_name"] or iou_xyxy(k["box"], det["box"]) < iou_thr
            for k in kept
        ):
            kept.append(det)
    return kept


def resolve_class_names(model_path: Path, n_logits: int) -> List[str]:
    """Find the class list for an ONNX model (see module docstring)."""
    for candidate in (
        model_path.with_suffix(".classes.json"),
        model_path.parent / "class_names.json",
    ):
        if candidate.exists():
            names = json.loads(candidate.read_text(encoding="utf-8"))
            if isinstance(names, dict):  # {"0": "basketball", ...}
                names = [names[k] for k in sorted(names, key=lambda k: int(k))]
            return [str(n) for n in names]
    if n_logits >= len(COCO91_NAMES):
        return list(COCO91_NAMES)
    return list(DEFAULT_TRAINED_CLASSES)


def rim_roi(
    hoop_box: Dict[str, float], frame_w: int, frame_h: int, widths: float, heights: float
) -> Optional[Tuple[int, int, int, int]]:
    """Crop around the rim: ``widths`` rim widths wide, ``heights`` rim heights tall.

    The rim sits in the upper third of the crop so the approach arc and the
    ball under the net are both inside. Returns integer x1, y1, x2, y2 or None.
    """
    try:
        x1, y1, x2, y2 = (float(hoop_box[k]) for k in ("x1", "y1", "x2", "y2"))
    except (KeyError, TypeError, ValueError):
        return None
    rw, rh = max(1.0, x2 - x1), max(1.0, y2 - y1)
    # Rim boxes are flat ellipses; a height prior from the width keeps the crop sane.
    rh = max(rh, rw * 0.35)
    cx = (x1 + x2) / 2.0
    half_w = rw * widths / 2.0
    top = y1 - rh * heights * 0.35
    bottom = y2 + rh * heights * 0.65
    # Never smaller than 96 px a side: tiny far-away rims still give a usable crop.
    half_w = max(half_w, 48.0)
    if bottom - top < 96:
        pad = (96 - (bottom - top)) / 2
        top, bottom = top - pad, bottom + pad
    rx1, rx2 = int(max(0, cx - half_w)), int(min(frame_w, cx + half_w))
    ry1, ry2 = int(max(0, top)), int(min(frame_h, bottom))
    if rx2 - rx1 < 16 or ry2 - ry1 < 16:
        return None
    return rx1, ry1, rx2, ry2


def square_crop(
    roi: Tuple[int, int, int, int], frame_w: int, frame_h: int
) -> Tuple[int, int, int, int]:
    """Grow ``roi`` to a square (shifted inward at frame edges).

    The model input is square; feeding a 2:1 crop would squash the ball into an
    ellipse, which costs recall exactly where the ball is smallest.
    """
    x1, y1, x2, y2 = roi
    side = min(max(x2 - x1, y2 - y1), frame_w, frame_h)
    cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    sx1 = int(round(min(max(0.0, cx - side / 2.0), frame_w - side)))
    sy1 = int(round(min(max(0.0, cy - side / 2.0), frame_h - side)))
    return sx1, sy1, sx1 + side, sy1 + side


class OnnxRFDETR:
    """Bare RF-DETR ONNX graph. ``predict`` returns boxes in input-image pixels."""

    def __init__(self, path: Path, threads: Optional[int] = None):
        import onnxruntime as ort

        options = ort.SessionOptions()
        if threads:
            options.intra_op_num_threads = int(threads)
        self.path = Path(path)
        self.session = ort.InferenceSession(
            str(self.path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        inp = self.session.get_inputs()[0]
        self.input_name = inp.name
        self.in_h, self.in_w = int(inp.shape[2]), int(inp.shape[3])
        names = [o.name for o in self.session.get_outputs()]
        self.boxes_name = next((n for n in names if "dets" in n or "boxes" in n), None)
        self.logits_name = next((n for n in names if "labels" in n or "logits" in n), None)
        if self.boxes_name is None or self.logits_name is None:
            raise ValueError(f"ONNX outputs must include boxes ('dets') and logits ('labels'); found {names}")
        n_logits = int(self.session.get_outputs()[names.index(self.logits_name)].shape[-1])
        self.class_names = resolve_class_names(self.path, n_logits)
        self.version = ort.__version__

    def predict(self, bgr: np.ndarray, conf_floor: float) -> List[Dict[str, Any]]:
        h, w = bgr.shape[:2]
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        resized = cv2.resize(rgb, (self.in_w, self.in_h), interpolation=cv2.INTER_LINEAR)
        tensor = (resized.astype(np.float32) / 255.0 - IMAGENET_MEAN) / IMAGENET_STD
        tensor = np.ascontiguousarray(tensor.transpose(2, 0, 1)[None])
        boxes, logits = self.session.run(
            [self.boxes_name, self.logits_name], {self.input_name: tensor}
        )
        boxes, logits = boxes[0], logits[0]
        n_cls = len(self.class_names)
        if logits.shape[-1] > n_cls:  # trailing no-object slot
            logits = logits[:, :n_cls]
        scores = _sigmoid(logits)
        out: List[Dict[str, Any]] = []
        for q, c in zip(*np.nonzero(scores >= conf_floor)):
            name = self.class_names[c]
            if name == "N/A":
                continue
            cx, cy, bw, bh = (float(v) for v in boxes[q])
            out.append(
                {
                    "class_name": name,
                    "confidence": float(scores[q, c]),
                    "box": [
                        max(0.0, (cx - bw / 2) * w),
                        max(0.0, (cy - bh / 2) * h),
                        min(float(w), (cx + bw / 2) * w),
                        min(float(h), (cy + bh / 2) * h),
                    ],
                }
            )
        return out


@dataclass
class RFDETRDetector:
    """Stateful per-video detector: full frame + rim ROI + zone thresholds + motion.

    ``model`` is anything with ``predict(bgr, conf_floor)`` and ``class_names``
    (``OnnxRFDETR`` in production; a stub in tests). Create one per video:
    the motion check keeps the previous frame.
    """

    model: Any
    config: RFDETRConfig = field(default_factory=RFDETRConfig)
    _prev_gray: Optional[np.ndarray] = field(default=None, repr=False)
    last_stats: Dict[str, Any] = field(default_factory=dict, repr=False)

    def reset(self) -> None:
        self._prev_gray = None

    def _keep_only_relevant(self, dets: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        from src.vision.ball_hoop_detector import _normalize_class_name

        out = []
        for d in dets:
            norm = _normalize_class_name(d["class_name"])
            if norm == "unknown":
                continue
            out.append({**d, "class_name": norm, "raw_class": d["class_name"]})
        return out

    def detect(
        self,
        frame: np.ndarray,
        hoop_box: Optional[Dict[str, float]] = None,
        conf_floor: Optional[float] = None,
    ) -> List[Dict[str, Any]]:
        """Return filtered detections: dicts with class_name (ball/hoop/backboard),
        confidence, box [x1, y1, x2, y2] in frame pixels, and ``pass`` (full/roi)."""
        cfg = self.config
        h, w = frame.shape[:2]
        floor = min(cfg.ball_conf_near_rim, cfg.hoop_conf)
        if conf_floor is not None:
            floor = min(floor, conf_floor)

        raw = [dict(d, **{"pass": "full"}) for d in self.model.predict(frame, floor)]
        roi = rim_roi(hoop_box, w, h, cfg.roi_widths, cfg.roi_heights) if hoop_box else None
        if roi is not None and cfg.roi_pass:
            x1, y1, x2, y2 = square_crop(roi, w, h)
            crop = frame[y1:y2, x1:x2]
            for d in self.model.predict(crop, cfg.ball_conf_near_rim):
                b = d["box"]
                raw.append(
                    dict(d, box=[b[0] + x1, b[1] + y1, b[2] + x1, b[3] + y1], **{"pass": "roi"})
                )

        dets = self._keep_only_relevant(raw)

        gray = cv2.cvtColor(cv2.resize(frame, (w // 2, h // 2)), cv2.COLOR_BGR2GRAY)
        moving = None
        if cfg.motion_check and self._prev_gray is not None and self._prev_gray.shape == gray.shape:
            moving = cv2.absdiff(gray, self._prev_gray) >= cfg.motion_diff_threshold
        self._prev_gray = gray

        kept: List[Dict[str, Any]] = []
        dropped_static = 0
        for d in dets:
            x1, y1, x2, y2 = d["box"]
            if x2 - x1 < 1 or y2 - y1 < 1:
                continue
            if d["class_name"] == "ball":
                near = roi is not None and (
                    roi[0] <= (x1 + x2) / 2 <= roi[2] and roi[1] <= (y1 + y2) / 2 <= roi[3]
                )
                thr = cfg.ball_conf_near_rim if near else cfg.ball_conf_elsewhere
                if d["confidence"] < thr:
                    continue
                d["zone"] = "rim" if near else "frame"
                if moving is not None and d["confidence"] < cfg.motion_keep_conf:
                    mx1, my1 = int(x1 // 2), int(y1 // 2)
                    mx2, my2 = max(mx1 + 1, int(x2 // 2)), max(my1 + 1, int(y2 // 2))
                    patch = moving[my1:my2, mx1:mx2]
                    if patch.size and float(patch.mean()) < cfg.motion_min_fraction:
                        dropped_static += 1
                        continue
            elif d["confidence"] < cfg.hoop_conf:
                continue
            kept.append(d)

        kept = nms_per_class(kept, cfg.nms_iou)
        balls = [d for d in kept if d["class_name"] == "ball"][: cfg.max_balls_per_frame]
        others = [d for d in kept if d["class_name"] != "ball"]
        self.last_stats = {"roi": roi, "dropped_static": dropped_static, "raw": len(raw)}
        return balls + others


def load_rfdetr_onnx(path: Path, config: Optional[RFDETRConfig] = None) -> RFDETRDetector:
    cfg = config or RFDETRConfig()
    return RFDETRDetector(model=OnnxRFDETR(Path(path), threads=cfg.threads), config=cfg)
