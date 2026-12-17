"""Run the full analysis pipeline on one video without Streamlit.

    .\\.venv\\Scripts\\python.exe scripts\\run_pipeline.py "Not required\\Horizontal 2.mp4" --max-frames 600
    .\\.venv\\Scripts\\python.exe scripts\\run_pipeline.py clip.mp4 --hoop 805,185,925,285 --out sessions/

Writes the same session folder as the Streamlit "Run analysis" button
(sessions/session_<timestamp>/ by default) with the sidebar's default settings.
There is no visual review step here, so an automatic hoop can never be
user-confirmed: without --hoop every outcome stays uncertain, exactly as in the
app before confirmation. Pass --hoop for a manual calibration.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.pipeline.run import (  # noqa: E402
    DEFAULT_BALL_CONF_THRESHOLD,
    DEFAULT_MODEL_PATH,
    DEFAULT_SHOT_COOLDOWN_SEC,
    run_video_file,
)


def parse_box(text: Optional[str]) -> Optional[Dict[str, float]]:
    """Parse ``x1,y1,x2,y2`` into a box dict; reject malformed or empty boxes."""
    if text is None:
        return None
    parts = [p.strip() for p in text.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("expected x1,y1,x2,y2")
    try:
        x1, y1, x2, y2 = (float(p) for p in parts)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"non-numeric box value: {text}") from exc
    if x2 <= x1 or y2 <= y1:
        raise argparse.ArgumentTypeError("box needs x2 > x1 and y2 > y1")
    return {"x1": x1, "y1": y1, "x2": x2, "y2": y2}


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("video", type=Path)
    ap.add_argument("--max-frames", type=int, default=None, help="process only the first N frames")
    ap.add_argument("--hoop", type=str, default=None, help="manual hoop box x1,y1,x2,y2 (pixels)")
    ap.add_argument("--rim", type=str, default=None, help="manual rim/scoring zone x1,y1,x2,y2 (pixels)")
    ap.add_argument("--out", type=Path, default=ROOT / "sessions", help="base folder for session_<timestamp>/")
    ap.add_argument("--cooldown", type=float, default=DEFAULT_SHOT_COOLDOWN_SEC, help="shot grouping cooldown (s)")
    ap.add_argument("--conf", type=float, default=DEFAULT_BALL_CONF_THRESHOLD, help="detection confidence threshold")
    ap.add_argument(
        "--model", "--yolo-model", dest="yolo_model", type=str, default=None,
        help="detector model: .onnx = RF-DETR (default models/rfdetr_ball_rim.onnx if present), .pt = YOLO",
    )
    ap.add_argument("--no-auto-rim", action="store_true", help="disable the automatic rim fallback")
    return ap


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if not args.video.exists():
        print(f"video not found: {args.video}", file=sys.stderr)
        return 2
    try:
        hoop = parse_box(args.hoop)
        rim = parse_box(args.rim)
    except argparse.ArgumentTypeError as exc:
        print(f"bad box: {exc}", file=sys.stderr)
        return 2
    yolo = args.yolo_model
    if yolo is None and DEFAULT_MODEL_PATH.exists():
        yolo = str(DEFAULT_MODEL_PATH)

    last_pct = [-1]

    def _progress(p: float) -> None:
        pct = int(p * 100)
        if pct // 10 != last_pct[0] // 10 or pct == 100:
            print(f"progress {pct}%", file=sys.stderr, flush=True)
        last_pct[0] = pct

    store, result, metadata = run_video_file(
        args.video,
        args.out,
        max_frames=args.max_frames,
        manual_hoop_box=hoop,
        manual_rim_zone=rim,
        shot_cooldown_sec=args.cooldown,
        yolo_model_path=yolo,
        ball_conf_threshold=args.conf,
        use_auto_rim_fallback=not args.no_auto_rim,
        progress_callback=_progress,
    )
    metrics = result.get("metrics_dict") or {}
    summary = {
        "session_dir": str(store.path),
        "video": str(args.video),
        "frames_processed": result.get("frames_done"),
        "fps": metadata.fps,
        "estimated_shot_attempts": metrics.get("estimated_shot_attempts"),
        "estimated_makes": metrics.get("estimated_makes"),
        "estimated_misses": metrics.get("estimated_misses"),
        "uncertain_outcomes": metrics.get("uncertain_outcomes"),
        "hoop_calibration_status": metrics.get("hoop_calibration_status"),
    }
    print(json.dumps(summary, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
