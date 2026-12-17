"""Compare the RF-DETR detector with the orange-HSV fallback on an unlabelled clip.

Without labels this cannot give recall or accuracy. It gives what an unlabelled
clip can honestly support:

* ball **detection rate** per frame for each detector, overall and in the rim zone
  (a rate, not recall: frames where the ball is truly out of view count as misses);
* agreement between the two detectors;
* CPU milliseconds per frame;
* a **contact sheet** of randomly sampled detections from each detector, so a
  person can count how many boxes are really on the ball (precision by eye), and
  a sheet of frames where neither detector found anything.

Example (repo root):
    python training/compare_on_video.py --video clip.mp4 --model models/rfdetr_ball_rim.onnx \
        --hoop-box 445,93,476,106 --stride 2 --out-dir tmp/compare_clip
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import cv2
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.vision.ball_hoop_detector import detect_orange_ball_fallback  # noqa: E402
from src.vision.rfdetr_backend import RFDETRConfig, load_rfdetr_onnx, rim_roi  # noqa: E402


def parse_box(text: Optional[str]) -> Optional[Dict[str, float]]:
    if not text:
        return None
    x1, y1, x2, y2 = (float(v) for v in text.split(","))
    return {"x1": x1, "y1": y1, "x2": x2, "y2": y2}


def crop_tile(frame: np.ndarray, box: Sequence[float], label: str, size: int = 160) -> np.ndarray:
    h, w = frame.shape[:2]
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    half = max(40, int(max(box[2] - box[0], box[3] - box[1]) * 3))
    x1, y1 = int(max(0, cx - half)), int(max(0, cy - half))
    x2, y2 = int(min(w, cx + half)), int(min(h, cy + half))
    tile = frame[y1:y2, x1:x2].copy()
    cv2.rectangle(
        tile,
        (int(box[0] - x1), int(box[1] - y1)),
        (int(box[2] - x1), int(box[3] - y1)),
        (0, 255, 0),
        1,
    )
    tile = cv2.resize(tile, (size, size), interpolation=cv2.INTER_NEAREST)
    cv2.putText(tile, label, (3, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 255), 1)
    return tile


def contact_sheet(tiles: List[np.ndarray], cols: int = 8) -> Optional[np.ndarray]:
    if not tiles:
        return None
    size = tiles[0].shape[0]
    rows = (len(tiles) + cols - 1) // cols
    sheet = np.zeros((rows * size, cols * size, 3), np.uint8)
    for i, t in enumerate(tiles):
        r, c = divmod(i, cols)
        sheet[r * size : (r + 1) * size, c * size : (c + 1) * size] = t
    return sheet


def rate(hits: int, n: int) -> Dict[str, Any]:
    return {"frames_with_ball": hits, "frames": n, "rate": round(hits / n, 4) if n else None}


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--video", type=Path, required=True)
    ap.add_argument("--model", type=Path, required=True, help="RF-DETR .onnx")
    ap.add_argument("--hoop-box", type=str, default=None, help="x1,y1,x2,y2 of the rim in pixels")
    ap.add_argument("--stride", type=int, default=1, help="process every Nth frame")
    ap.add_argument("--max-frames", type=int, default=None)
    ap.add_argument("--no-roi", action="store_true", help="disable the rim-ROI pass")
    ap.add_argument("--no-motion", action="store_true", help="disable the motion check")
    ap.add_argument("--threads", type=int, default=None)
    ap.add_argument("--sheet-size", type=int, default=48, help="tiles per contact sheet")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args(argv)

    hoop = parse_box(args.hoop_box)
    cfg = RFDETRConfig(roi_pass=not args.no_roi, motion_check=not args.no_motion, threads=args.threads)
    det = load_rfdetr_onnx(args.model, cfg)
    args.out_dir.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(str(args.video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    rows: List[Dict[str, Any]] = []
    kept_frames: Dict[int, bytes] = {}  # JPEG-encoded, so long clips fit in memory
    times: List[float] = []
    idx = -1
    roi = None
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        idx += 1
        if idx % args.stride:
            # Keep the motion reference current even on skipped frames.
            continue
        if args.max_frames and len(rows) >= args.max_frames:
            break
        h, w = frame.shape[:2]
        if hoop and roi is None:
            roi = rim_roi(hoop, w, h, cfg.roi_widths, cfg.roi_heights)
        t0 = time.perf_counter()
        model_dets = det.detect(frame, hoop_box=hoop)
        times.append((time.perf_counter() - t0) * 1000)
        balls = [d for d in model_dets if d["class_name"] == "ball"]
        hsv = detect_orange_ball_fallback(frame, idx, idx / fps, context={"hoop_box": hoop} if hoop else None)
        best = balls[0] if balls else None
        row = {
            "frame_index": idx,
            "rfdetr_ball": int(best is not None),
            "rfdetr_conf": round(best["confidence"], 3) if best else "",
            "rfdetr_box": ",".join(f"{v:.1f}" for v in best["box"]) if best else "",
            "rfdetr_pass": best["pass"] if best else "",
            "hsv_ball": int(hsv is not None),
            "hsv_box": f"{hsv['x1']},{hsv['y1']},{hsv['x2']},{hsv['y2']}" if hsv else "",
            "rfdetr_hoops": sum(1 for d in model_dets if d["class_name"] in ("hoop", "backboard")),
        }
        if roi is not None:
            def in_roi(b: Sequence[float]) -> bool:
                cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
                return roi[0] <= cx <= roi[2] and roi[1] <= cy <= roi[3]

            row["rfdetr_ball_rim"] = int(any(in_roi(d["box"]) for d in balls))
            row["hsv_ball_rim"] = int(
                hsv is not None and in_roi([hsv["x1"], hsv["y1"], hsv["x2"], hsv["y2"]])
            )
        rows.append(row)
        kept_frames[idx] = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes()
    cap.release()
    if not rows:
        print("no frames read", file=sys.stderr)
        return 2

    with open(args.out_dir / "per_frame.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[-1].keys()))
        writer.writeheader()
        writer.writerows(rows)

    n = len(rows)
    both = sum(r["rfdetr_ball"] and r["hsv_ball"] for r in rows)
    summary: Dict[str, Any] = {
        "video": args.video.name,
        "model": args.model.name,
        "model_classes": det.model.class_names[:5] + (["..."] if len(det.model.class_names) > 5 else []),
        "stride": args.stride,
        "hoop_box": hoop,
        "rim_roi": roi,
        "config": {k: v for k, v in vars(cfg).items()},
        "rfdetr": rate(sum(r["rfdetr_ball"] for r in rows), n),
        "hsv": rate(sum(r["hsv_ball"] for r in rows), n),
        "both": both,
        "rfdetr_only": sum(r["rfdetr_ball"] and not r["hsv_ball"] for r in rows),
        "hsv_only": sum(r["hsv_ball"] and not r["rfdetr_ball"] for r in rows),
        "rfdetr_ms_per_frame": {
            "median": round(statistics.median(times), 1),
            "p90": round(sorted(times)[int(0.9 * (len(times) - 1))], 1),
        },
        "note": "Detection RATE on an unlabelled clip, not recall. Count true balls on the contact sheets.",
    }
    if roi is not None:
        summary["rfdetr_rim_zone"] = rate(sum(r["rfdetr_ball_rim"] for r in rows), n)
        summary["hsv_rim_zone"] = rate(sum(r["hsv_ball_rim"] for r in rows), n)
    (args.out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    def frame_at(i: int) -> np.ndarray:
        return cv2.imdecode(np.frombuffer(kept_frames[i], np.uint8), cv2.IMREAD_COLOR)

    rng = random.Random(args.seed)
    for name, key, box_key in (("rfdetr", "rfdetr_ball", "rfdetr_box"), ("hsv", "hsv_ball", "hsv_box")):
        hits = [r for r in rows if r[key]]
        sample = sorted(rng.sample(hits, min(args.sheet_size, len(hits))), key=lambda r: r["frame_index"])
        tiles = [
            crop_tile(
                frame_at(r["frame_index"]),
                [float(v) for v in r[box_key].split(",")],
                f"{r['frame_index']} {r.get('rfdetr_conf', '') if name == 'rfdetr' else ''}",
            )
            for r in sample
        ]
        sheet = contact_sheet(tiles)
        if sheet is not None:
            cv2.imwrite(str(args.out_dir / f"sheet_{name}.jpg"), sheet)
    misses = [r for r in rows if not r["rfdetr_ball"] and not r["hsv_ball"]]
    sample = sorted(rng.sample(misses, min(24, len(misses))), key=lambda r: r["frame_index"])
    tiles = []
    for r in sample:
        f = frame_at(r["frame_index"])
        t = cv2.resize(f, (320, int(320 * f.shape[0] / f.shape[1])))
        cv2.putText(t, str(r["frame_index"]), (3, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)
        tiles.append(t)
    if tiles:
        th, tw = tiles[0].shape[:2]
        cols = 4
        sheet = np.zeros((((len(tiles) + cols - 1) // cols) * th, cols * tw, 3), np.uint8)
        for i, t in enumerate(tiles):
            r_, c_ = divmod(i, cols)
            sheet[r_ * th : (r_ + 1) * th, c_ * tw : (c_ + 1) * tw] = t
        cv2.imwrite(str(args.out_dir / "sheet_neither.jpg"), sheet)

    print(json.dumps({k: summary[k] for k in summary if k not in ("config", "model_classes")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
