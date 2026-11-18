"""Reprocess a video's pose coverage with and without the ROI retry.

Run with the project's own Python (needs the real MediaPipe Pose), e.g.:

    .\\.venv\\Scripts\\python.exe scripts\\pose_coverage_report.py "Not required\\Video 1.mp4"

Writes pose_coverage_report.json (and per-frame CSVs) next to --out and prints
coverage by source, failure reasons and timestamps of the remaining gaps.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.vision.pose_tracker import PoseTracker, summarize_pose_coverage  # noqa: E402


def _runs(detected, fps, min_gap_frames):
    """Timestamps of undetected stretches at least ``min_gap_frames`` long."""
    gaps, start = [], None
    for i, d in enumerate(list(detected) + [1]):
        if not d and start is None:
            start = i
        elif d and start is not None:
            if i - start >= min_gap_frames:
                gaps.append({"start_sec": round(start / fps, 2), "end_sec": round((i - 1) / fps, 2), "frames": i - start})
            start = None
    return gaps


def run(video: Path, roi_retry: bool, max_frames):
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    tracker = PoseTracker(enable_roi_retry=roi_retry)
    rows, i = [], 0
    while max_frames is None or i < max_frames:
        ok, frame = cap.read()
        if not ok:
            break
        rows.append(tracker.process(i, frame).to_flat_dict())
        i += 1
    tracker.close()
    cap.release()
    df = pd.DataFrame(rows)
    det = df["detected"].astype(int)
    return df, {
        "roi_retry": roi_retry,
        "frames": int(len(df)),
        "fps": round(float(fps), 3),
        "pose_detection_rate": round(float(det.mean()), 4),
        **summarize_pose_coverage(rows),
        "longest_gaps": sorted(_runs(det, fps, int(fps)), key=lambda g: -g["frames"])[:10],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video", type=Path)
    ap.add_argument("--out", type=Path, default=Path("sessions/_pose_coverage"))
    ap.add_argument("--max-frames", type=int, default=None)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    report = {"video": str(args.video)}
    for name, flag in (("before_full_frame_only", False), ("after_roi_retry", True)):
        df, summary = run(args.video, flag, args.max_frames)
        df.to_csv(args.out / f"pose_{name}.csv", index=False)
        report[name] = summary
        print(name, json.dumps({k: v for k, v in summary.items() if k != "longest_gaps"}))
    (args.out / "pose_coverage_report.json").write_text(json.dumps(report, indent=2))
    print("wrote", args.out / "pose_coverage_report.json")


if __name__ == "__main__":
    main()
