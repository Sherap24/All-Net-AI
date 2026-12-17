"""Evaluate a trained RF-DETR detector against the orange-HSV baseline on the same frames.

Inputs
------
--model     Exported ONNX file (``.onnx``, run with ONNX Runtime on CPU, no torch needed) or a
            ``.pth``/``.ckpt`` RF-DETR checkpoint (needs ``pip install rfdetr``).
--frames    Folder of images, or --video for a video file.
--labels    Optional COCO JSON with ground truth. Without it only detections and
            runtime are reported, and no accuracy number is produced.

Outputs (in --out-dir)
----------------------
detections.csv   every detection above --conf-floor, per frame and class (raw, unfiltered by tracking)
baseline.csv     orange-HSV detector output (src.vision.ball_hoop_detector.detect_orange_ball_fallback)
metrics.json     runtime per frame (CPU), and when --labels is given: ball recall / precision at
                 --conf-thresholds and --iou, and rim/backboard hit rates, each with Wilson 95% CIs
overlays/        optional annotated JPGs (--save-overlays N)

Recall definitions (all counted per labelled object, never per frame, so frames with no
labelled ball do not inflate anything):
  recall@IoU   a ground-truth ball counts as found when a detection of the same class with
               IoU >= --iou exists at confidence >= threshold.
  recall@dist  ... or when a detection centre lies within --dist-frac * ball_diameter of the
               ground-truth centre (more forgiving for tiny, blurred balls).
Small balls (shorter side < --small-px) are also reported separately.
Missing ground truth is never treated as "no ball": images without ball labels are excluded
from recall and only enter the false-positive count when --labels marks them as annotated.

Example:
    python training/eval_detector.py --model models/rfdetr_small.onnx \
        --frames data/bb_merged/test --labels data/bb_merged/test/_annotations.coco.json \
        --out-dir tmp/eval_run
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)

DET_FIELDS = ["frame_id", "class_name", "confidence", "x1", "y1", "x2", "y2"]


# --------------------------------------------------------------------------- statistics


def wilson_interval(successes: int, total: int, z: float = 1.96) -> Optional[Tuple[float, float]]:
    if total <= 0:
        return None
    p = successes / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def rate(successes: int, total: int) -> Dict[str, Any]:
    ci = wilson_interval(successes, total)
    return {
        "hits": successes,
        "n": total,
        "rate": None if total == 0 else round(successes / total, 4),
        "wilson95": None if ci is None else [round(ci[0], 4), round(ci[1], 4)],
    }


def iou_xyxy(a: Sequence[float], b: Sequence[float]) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


# --------------------------------------------------------------------------- detectors


class OnnxDetector:
    """RF-DETR ONNX graph via ONNX Runtime. Preprocessing and decoding follow the documented
    reference: resize without antialiasing, ImageNet normalisation, outputs matched by name
    (``dets`` = normalised cxcywh, ``labels`` = raw logits), per-class sigmoid scores."""

    def __init__(self, path: Path, class_names: Sequence[str], threads: Optional[int]):
        import onnxruntime as ort

        options = ort.SessionOptions()
        if threads:
            options.intra_op_num_threads = threads
        self.session = ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])
        shape = self.session.get_inputs()[0].shape
        self.input_name = self.session.get_inputs()[0].name
        self.in_h, self.in_w = int(shape[2]), int(shape[3])
        names = [o.name for o in self.session.get_outputs()]
        self.boxes_name = next((n for n in names if "dets" in n), None)
        self.logits_name = next((n for n in names if "labels" in n), None)
        if self.boxes_name is None or self.logits_name is None:
            raise SystemExit(f"ONNX outputs must include 'dets' and 'labels'; found {names}")
        self.class_names = list(class_names)
        self.describe = f"onnxruntime CPU {ort.__version__}, input {self.in_w}x{self.in_h}, threads={threads or 'default'}"

    def predict(self, bgr: np.ndarray, conf_floor: float) -> List[Dict[str, Any]]:
        h, w = bgr.shape[:2]
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        resized = cv2.resize(rgb, (self.in_w, self.in_h), interpolation=cv2.INTER_LINEAR)
        tensor = (resized.astype(np.float32) / 255.0 - IMAGENET_MEAN) / IMAGENET_STD
        tensor = np.ascontiguousarray(tensor.transpose(2, 0, 1)[None])
        out = self.session.run([self.boxes_name, self.logits_name], {self.input_name: tensor})
        boxes, logits = out[0][0], out[1][0]
        # Contiguous 0-based training ids put the "no object" slot last.
        n_cls = len(self.class_names)
        if logits.shape[-1] > n_cls:
            logits = logits[:, :n_cls]
        scores = 1.0 / (1.0 + np.exp(-np.clip(logits, -88, 88)))
        dets = []
        qi, ci = np.nonzero(scores >= conf_floor)
        for q, c in zip(qi, ci):
            cx, cy, bw, bh = boxes[q].astype(np.float32)
            dets.append(
                {
                    "class_name": self.class_names[c],
                    "confidence": float(scores[q, c]),
                    "box": [(cx - bw / 2) * w, (cy - bh / 2) * h, (cx + bw / 2) * w, (cy + bh / 2) * h],
                }
            )
        return dets


class CheckpointDetector:
    """RF-DETR PyTorch checkpoint (CPU or GPU)."""

    def __init__(self, path: Path, model_size: str, resolution: Optional[int], class_names: Sequence[str], device: str):
        try:
            import rfdetr
        except ImportError as exc:
            raise SystemExit("Checkpoint evaluation needs: pip install rfdetr") from exc
        kwargs: Dict[str, Any] = {"pretrain_weights": str(path), "device": device}
        if resolution:
            kwargs["resolution"] = resolution
        cls = {"small": rfdetr.RFDETRSmall, "medium": rfdetr.RFDETRMedium}[model_size]
        self.model = cls(**kwargs)
        self.class_names = list(class_names) or list(self.model.class_names)
        self.describe = f"rfdetr checkpoint ({model_size}) on {device}, rfdetr {getattr(rfdetr, '__version__', '?')}"

    def predict(self, bgr: np.ndarray, conf_floor: float) -> List[Dict[str, Any]]:
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        det = self.model.predict(rgb, threshold=conf_floor)
        names = list(self.model.class_names)
        out = []
        for box, conf, cid in zip(det.xyxy, det.confidence, det.class_id):
            cid = int(cid)
            name = names[cid] if 0 <= cid < len(names) else str(cid)
            out.append({"class_name": name, "confidence": float(conf), "box": [float(v) for v in box]})
        return out


def load_hsv_baseline():
    """Import the repository's orange-HSV fallback (read-only). Returns (function, error)."""
    sys.path.insert(0, str(REPO_ROOT))
    try:
        from src.vision.ball_hoop_detector import detect_orange_ball_fallback
    except Exception as exc:  # environment dependent (e.g. pandas missing outside the repo venv)
        return None, f"{type(exc).__name__}: {exc}"
    return detect_orange_ball_fallback, None


def hsv_baseline(fn, bgr: np.ndarray, idx: int, fps: float) -> List[Dict[str, Any]]:
    """Orange-HSV fallback called with no tracking context (a single-frame, context-free call)."""
    det = fn(bgr, idx, idx / fps if fps > 0 else 0.0, context=None)
    if det is None:
        return []
    return [
        {
            "class_name": "basketball",
            "confidence": float(det["confidence"]),
            "box": [float(det["x1"]), float(det["y1"]), float(det["x2"]), float(det["y2"])],
        }
    ]


# --------------------------------------------------------------------------- data


def load_frames(args: argparse.Namespace) -> List[Tuple[str, np.ndarray, int, float]]:
    """[(frame_id, bgr, index, fps)] - fully decoded frames; fine for evaluation-sized sets."""
    frames: List[Tuple[str, np.ndarray, int, float]] = []
    if args.video:
        cap = cv2.VideoCapture(str(args.video))
        if not cap.isOpened():
            raise SystemExit(f"Cannot open video {args.video}")
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        idx = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if idx % args.stride == 0:
                frames.append((f"f{idx:07d}", frame, idx, fps))
            idx += 1
            if args.max_frames and len(frames) >= args.max_frames:
                break
        cap.release()
        return frames
    files = sorted(p for p in Path(args.frames).iterdir() if p.suffix.lower() in IMAGE_EXTS)
    files = files[:: args.stride]
    if args.max_frames:
        files = files[: args.max_frames]
    for i, p in enumerate(files):
        data = np.fromfile(str(p), dtype=np.uint8)
        img = cv2.imdecode(data, cv2.IMREAD_COLOR)
        if img is None:
            print(f"skip unreadable {p}", file=sys.stderr)
            continue
        frames.append((p.name, img, i, 30.0))
    return frames


def load_labels(path: Path, frame_ids: Sequence[str]) -> Tuple[Dict[str, List[Dict[str, Any]]], List[str]]:
    """frame_id (file name) -> ground-truth boxes. Returns (labels, class names)."""
    with path.open("r", encoding="utf-8") as fh:
        coco = json.load(fh)
    cats = {int(c["id"]): str(c["name"]) for c in coco["categories"]}
    by_name = {str(img["file_name"]): int(img["id"]) for img in coco["images"]}
    anns: Dict[int, List[dict]] = defaultdict(list)
    for a in coco["annotations"]:
        anns[int(a["image_id"])].append(a)
    labels: Dict[str, List[Dict[str, Any]]] = {}
    for fid in frame_ids:
        key = fid if fid in by_name else Path(fid).name
        if key not in by_name:
            continue
        rows = []
        for a in anns.get(by_name[key], []):
            x, y, w, h = a["bbox"]
            rows.append({"class_name": cats[int(a["category_id"])], "box": [x, y, x + w, y + h], "crowd": int(a.get("iscrowd", 0))})
        labels[fid] = rows
    return labels, [cats[k] for k in sorted(cats)]


# --------------------------------------------------------------------------- scoring


def score_class(
    cls: str,
    labels: Dict[str, List[Dict[str, Any]]],
    preds: Dict[str, List[Dict[str, Any]]],
    thresholds: Sequence[float],
    iou_thr: float,
    dist_frac: float,
    small_px: float,
) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for thr in thresholds:
        found_iou = found_dist = n_gt = 0
        small_found = small_n = 0
        tp_pred = n_pred = 0
        for fid, gts in labels.items():
            g = [x for x in gts if x["class_name"] == cls and not x["crowd"]]
            p = [x for x in preds.get(fid, []) if x["class_name"] == cls and x["confidence"] >= thr]
            n_pred += len(p)
            matched_pred = set()
            for gt in g:
                n_gt += 1
                gw, gh = gt["box"][2] - gt["box"][0], gt["box"][3] - gt["box"][1]
                is_small = min(gw, gh) < small_px
                small_n += int(is_small)
                gcx, gcy = (gt["box"][0] + gt["box"][2]) / 2, (gt["box"][1] + gt["box"][3]) / 2
                hit_iou = hit_dist = False
                for j, pr in enumerate(p):
                    if iou_xyxy(gt["box"], pr["box"]) >= iou_thr:
                        hit_iou = True
                        matched_pred.add(j)
                    pcx, pcy = (pr["box"][0] + pr["box"][2]) / 2, (pr["box"][1] + pr["box"][3]) / 2
                    if math.hypot(pcx - gcx, pcy - gcy) <= dist_frac * max(gw, gh):
                        hit_dist = True
                        matched_pred.add(j)
                found_iou += int(hit_iou)
                found_dist += int(hit_dist)
                small_found += int(hit_iou and is_small)
            tp_pred += len(matched_pred)
        out[f"conf>={thr}"] = {
            "recall_iou": rate(found_iou, n_gt),
            "recall_centre_dist": rate(found_dist, n_gt),
            "recall_iou_small_objects": rate(small_found, small_n),
            "precision_proxy": rate(tp_pred, n_pred),
        }
    return out


def runtime_stats(times_ms: List[float]) -> Dict[str, Any]:
    if not times_ms:
        return {"n": 0}
    s = sorted(times_ms)
    return {
        "n": len(s),
        "mean_ms": round(statistics.fmean(s), 2),
        "median_ms": round(s[len(s) // 2], 2),
        "p95_ms": round(s[min(len(s) - 1, int(0.95 * len(s)))], 2),
        "max_ms": round(s[-1], 2),
    }


def draw_overlay(bgr: np.ndarray, dets: List[Dict[str, Any]], gts: Optional[List[Dict[str, Any]]], thr: float) -> np.ndarray:
    img = bgr.copy()
    for g in gts or []:
        x1, y1, x2, y2 = (int(v) for v in g["box"])
        cv2.rectangle(img, (x1, y1), (x2, y2), (0, 200, 0), 1)
    for d in dets:
        if d["confidence"] < thr:
            continue
        x1, y1, x2, y2 = (int(v) for v in d["box"])
        cv2.rectangle(img, (x1, y1), (x2, y2), (0, 0, 255), 2)
        cv2.putText(img, f"{d['class_name']} {d['confidence']:.2f}", (x1, max(10, y1 - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 255), 1)
    return img


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    p.add_argument("--model", type=Path, help="ONNX file or RF-DETR checkpoint (.pth/.ckpt). Omit with --baseline-only.")
    p.add_argument("--model-size", choices=("small", "medium"), default="small", help="Checkpoint models only.")
    p.add_argument("--resolution", type=int, help="Checkpoint models only; the training resolution.")
    p.add_argument("--device", default="cpu", help="Checkpoint models only.")
    p.add_argument("--classes", default="basketball,rim,backboard",
                   help="Class names in training order (the order in the training COCO categories).")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--frames", type=Path, help="Folder of images.")
    src.add_argument("--video", type=Path, help="Video file.")
    p.add_argument("--labels", type=Path, help="COCO JSON with ground truth for the frames.")
    p.add_argument("--out-dir", type=Path, default=Path("tmp/eval_detector"))
    p.add_argument("--stride", type=int, default=1, help="Use every Nth frame.")
    p.add_argument("--max-frames", type=int)
    p.add_argument("--conf-floor", type=float, default=0.05, help="Lowest confidence kept in detections.csv.")
    p.add_argument("--conf-thresholds", default="0.3,0.5", help="Thresholds for the metrics table.")
    p.add_argument("--iou", type=float, default=0.5)
    p.add_argument("--dist-frac", type=float, default=0.5, help="Centre-distance match, as a fraction of the box's long side.")
    p.add_argument("--small-px", type=float, default=32.0)
    p.add_argument("--threads", type=int, help="ONNX Runtime CPU threads (default: runtime decides).")
    p.add_argument("--warmup", type=int, default=3)
    p.add_argument("--no-baseline", action="store_true", help="Skip the orange-HSV comparison.")
    p.add_argument("--baseline-only", action="store_true", help="Run only the HSV baseline.")
    p.add_argument("--save-overlays", type=int, default=0, help="Write N annotated frames.")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)
    if not args.baseline_only and not args.model:
        raise SystemExit("--model is required unless --baseline-only is set")
    classes = [c.strip() for c in args.classes.split(",") if c.strip()]
    thresholds = [float(t) for t in args.conf_thresholds.split(",") if t.strip()]
    args.out_dir.mkdir(parents=True, exist_ok=True)

    frames = load_frames(args)
    if not frames:
        raise SystemExit("No frames to evaluate.")
    frame_ids = [f[0] for f in frames]
    labels: Dict[str, List[Dict[str, Any]]] = {}
    if args.labels:
        labels, label_classes = load_labels(args.labels, frame_ids)
        print(f"labels: {len(labels)} of {len(frames)} frames have an entry in {args.labels.name}; classes={label_classes}")
        if not labels:
            print("WARNING: no frame names matched the label file; accuracy will not be reported", file=sys.stderr)

    detector = None
    describe = "none"
    if not args.baseline_only:
        if args.model.suffix.lower() == ".onnx":
            detector = OnnxDetector(args.model, classes, args.threads)
        else:
            detector = CheckpointDetector(args.model, args.model_size, args.resolution, classes, args.device)
        describe = detector.describe
        for _, img, _, _ in frames[: max(0, args.warmup)]:
            detector.predict(img, args.conf_floor)

    hsv_fn, baseline_skipped = None, None
    if args.no_baseline:
        baseline_skipped = "--no-baseline"
    else:
        hsv_fn, err = load_hsv_baseline()
        if hsv_fn is None:
            baseline_skipped = f"HSV baseline import failed ({err}); run from the repo venv with onnxruntime installed to compare"
            print(f"WARNING: {baseline_skipped}", file=sys.stderr)

    preds: Dict[str, List[Dict[str, Any]]] = {}
    base_preds: Dict[str, List[Dict[str, Any]]] = {}
    model_ms: List[float] = []
    base_ms: List[float] = []
    for fid, img, idx, fps in frames:
        if detector is not None:
            t0 = time.perf_counter()
            preds[fid] = detector.predict(img, args.conf_floor)
            model_ms.append((time.perf_counter() - t0) * 1000.0)
        if hsv_fn is not None:
            t0 = time.perf_counter()
            base_preds[fid] = hsv_baseline(hsv_fn, img, idx, fps)
            base_ms.append((time.perf_counter() - t0) * 1000.0)

    def dump(path: Path, table: Dict[str, List[Dict[str, Any]]]) -> None:
        with path.open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=DET_FIELDS)
            w.writeheader()
            for fid, dets in table.items():
                for d in dets:
                    w.writerow({"frame_id": fid, "class_name": d["class_name"], "confidence": round(d["confidence"], 4),
                                "x1": round(d["box"][0], 2), "y1": round(d["box"][1], 2),
                                "x2": round(d["box"][2], 2), "y2": round(d["box"][3], 2)})

    if preds:
        dump(args.out_dir / "detections.csv", preds)
    if base_preds:
        dump(args.out_dir / "baseline.csv", base_preds)

    n_with_ball_det = {}
    for name, table in (("model", preds), ("hsv_baseline", base_preds)):
        if table:
            hits = sum(1 for dets in table.values() if any(d["class_name"] == "basketball" and d["confidence"] >= thresholds[0] for d in dets))
            n_with_ball_det[name] = {"frames_with_ball_detection": hits, "frames": len(table), "threshold": thresholds[0],
                                     "note": "detection presence, NOT accuracy; no ground truth involved"}

    metrics: Dict[str, Any] = {
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "model": None if args.baseline_only else str(args.model),
        "runtime_environment": describe,
        "frames_evaluated": len(frames),
        "source": str(args.video or args.frames),
        "stride": args.stride,
        "labels_file": str(args.labels) if args.labels else None,
        "frames_with_label_entry": len(labels),
        "runtime_cpu_ms_per_frame": {
            "model_including_preprocess_and_decode": runtime_stats(model_ms),
            "hsv_baseline": runtime_stats(base_ms),
            "note": "Wall-clock on this machine, single frame at a time; compare only within one run.",
        },
        "detection_presence": n_with_ball_det,
        "hsv_baseline_skipped_reason": baseline_skipped,
        "matching": {"iou": args.iou, "centre_dist_frac_of_long_side": args.dist_frac, "small_object_px": args.small_px},
        "accuracy": None,
    }
    if labels:
        acc: Dict[str, Any] = {"model": {}, "hsv_baseline": {}}
        for cls in classes:
            if preds:
                acc["model"][cls] = score_class(cls, labels, preds, thresholds, args.iou, args.dist_frac, args.small_px)
        if base_preds:
            acc["hsv_baseline"]["basketball"] = score_class("basketball", labels, base_preds, thresholds, args.iou, args.dist_frac, args.small_px)
        acc["interpretation"] = (
            "Rates are per labelled object with Wilson 95% intervals. Frames drawn from one video are correlated, "
            "so these intervals understate uncertainty; report results per held-out session before making any claim. "
            "HSV baseline confidences are heuristic scores, not probabilities."
        )
        metrics["accuracy"] = acc
    (args.out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")

    if args.save_overlays:
        ov = args.out_dir / "overlays"
        ov.mkdir(exist_ok=True)
        for fid, img, _, _ in frames[: args.save_overlays]:
            dets = preds.get(fid, []) + [dict(d, class_name="hsv:" + d["class_name"]) for d in base_preds.get(fid, [])]
            cv2.imwrite(str(ov / (Path(fid).stem + ".jpg")), draw_overlay(img, dets, labels.get(fid), thresholds[0]))

    print(json.dumps({k: metrics[k] for k in ("runtime_environment", "frames_evaluated", "runtime_cpu_ms_per_frame", "detection_presence")}, indent=2))
    if metrics["accuracy"]:
        for who in ("model", "hsv_baseline"):
            ball = metrics["accuracy"][who].get("basketball")
            if ball:
                key = f"conf>={thresholds[0]}"
                print(f"{who} basketball @ {key}: recall(IoU) {ball[key]['recall_iou']}  recall(dist) {ball[key]['recall_centre_dist']}")
    print(f"Wrote {args.out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
