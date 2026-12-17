"""Sample frames from owner videos for labelling.

Two selection modes are combined:

* uniform  - evenly spaced frames across the whole video (``--uniform-every-sec``
  or ``--uniform-count``), so labels cover idle time, setup and hard negatives;
* motion   - extra frames drawn with probability proportional to frame-to-frame
  motion, measured inside a region around the rim when ``--hoop-box`` is given
  (otherwise over the whole frame). This oversamples shots in flight and near
  the rim, which is where the detector matters most.

Output: JPGs named ``<session>__<sha256[:12]>__f<frame:07d>.jpg`` plus
``frames_manifest.csv`` keyed by (video_sha256, frame_index). Re-running on the
same video skips frames already in the manifest. ``build_dataset.py`` reads the
manifest to recover session ids for owner labels.

Example:
    python training/extract_frames.py --video "Not required/Horizontal 2.mp4" \
        --out tmp/frames_smoke --uniform-every-sec 2 --motion-count 40 \
        --hoop-box 900,250,1010,330
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

MANIFEST_NAME = "frames_manifest.csv"
MANIFEST_FIELDS = [
    "file_name",
    "session_id",
    "video_path",
    "video_sha256",
    "frame_index",
    "time_sec",
    "fps",
    "width",
    "height",
    "selection",
    "motion_score",
    "motion_region",
    "extracted_at",
]


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def safe_session(text: str) -> str:
    token = re.sub(r"[^A-Za-z0-9_-]+", "_", text).strip("_")
    # "__" is the field separator in output file names.
    return re.sub(r"_{2,}", "_", token) or "session"


def parse_box(text: Optional[str]) -> Optional[Tuple[float, float, float, float]]:
    if not text:
        return None
    parts = [float(p) for p in text.split(",")]
    if len(parts) != 4 or parts[2] <= parts[0] or parts[3] <= parts[1]:
        raise SystemExit("--hoop-box must be x1,y1,x2,y2 with x2>x1 and y2>y1 (pixels of the decoded frame)")
    return parts[0], parts[1], parts[2], parts[3]


def motion_region(
    hoop: Optional[Tuple[float, float, float, float]],
    width: int,
    height: int,
    side_mult: float,
    up_mult: float,
    down_mult: float,
) -> Tuple[int, int, int, int]:
    """Region around the rim: ``side_mult`` rim widths left/right, ``up_mult`` above and
    ``down_mult`` below (in rim widths), clipped to the frame."""
    if hoop is None:
        return 0, 0, width, height
    x1, y1, x2, y2 = hoop
    rim_w = max(1.0, x2 - x1)
    cx = (x1 + x2) / 2.0
    rx1 = int(max(0, cx - side_mult * rim_w))
    rx2 = int(min(width, cx + side_mult * rim_w))
    ry1 = int(max(0, y1 - up_mult * rim_w))
    ry2 = int(min(height, y2 + down_mult * rim_w))
    if rx2 - rx1 < 8 or ry2 - ry1 < 8:
        return 0, 0, width, height
    return rx1, ry1, rx2, ry2


def compute_motion(
    video: Path,
    region: Tuple[int, int, int, int],
    analysis_width: int,
    diff_threshold: int,
) -> Tuple[np.ndarray, int]:
    """Per-frame share of changed pixels (vs the previous frame) inside ``region``."""
    cap = cv2.VideoCapture(str(video))
    scores: List[float] = []
    prev = None
    x1, y1, x2, y2 = region
    scale = None
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        crop = frame[y1:y2, x1:x2]
        if scale is None:
            scale = min(1.0, analysis_width / max(1, crop.shape[1]))
        if scale < 1.0:
            crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        gray = cv2.GaussianBlur(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), (5, 5), 0)
        if prev is None:
            scores.append(0.0)
        else:
            diff = cv2.absdiff(gray, prev)
            scores.append(float(np.count_nonzero(diff > diff_threshold)) / diff.size)
        prev = gray
    cap.release()
    return np.asarray(scores, dtype=np.float64), len(scores)


def uniform_indices(n_frames: int, fps: float, every_sec: Optional[float], count: Optional[int]) -> List[int]:
    if n_frames <= 0:
        return []
    if count:
        count = min(count, n_frames)
        return sorted({int(round(i * (n_frames - 1) / max(1, count - 1))) for i in range(count)})
    step = max(1, int(round((every_sec or 1.0) * (fps if fps > 0 else 30.0))))
    return list(range(0, n_frames, step))


def motion_indices(
    scores: np.ndarray,
    count: int,
    exclude: Sequence[int],
    min_gap: int,
    rng: np.random.Generator,
) -> List[int]:
    """Weighted sampling without replacement, keeping ``min_gap`` frames apart."""
    if count <= 0 or scores.size == 0:
        return []
    weights = scores.copy()
    weights[weights < np.percentile(weights, 50)] = 0.0  # ignore the quiet half of the video
    blocked = np.zeros(scores.size, dtype=bool)
    for idx in exclude:
        blocked[max(0, idx - min_gap // 2): idx + min_gap // 2 + 1] = True
    chosen: List[int] = []
    while len(chosen) < count:
        w = np.where(blocked, 0.0, weights)
        total = w.sum()
        if total <= 0:
            break
        idx = int(rng.choice(scores.size, p=w / total))
        chosen.append(idx)
        blocked[max(0, idx - min_gap): idx + min_gap + 1] = True
    return sorted(chosen)


def load_manifest(path: Path) -> Dict[Tuple[str, int], dict]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8", newline="") as fh:
        return {(r["video_sha256"], int(r["frame_index"])): r for r in csv.DictReader(fh)}


def write_frames(
    video: Path,
    wanted: Dict[int, Tuple[str, float]],
    out_dir: Path,
    session: str,
    sha: str,
    fps: float,
    region_text: str,
    jpeg_quality: int,
) -> List[dict]:
    rows: List[dict] = []
    cap = cv2.VideoCapture(str(video))
    idx = 0
    remaining = set(wanted)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
    while remaining:
        ok, frame = cap.read()
        if not ok:
            break
        if idx in remaining:
            name = f"{session}__{sha[:12]}__f{idx:07d}.jpg"
            ok_enc, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, jpeg_quality])
            if ok_enc:
                buf.tofile(str(out_dir / name))
                selection, score = wanted[idx]
                rows.append(
                    {
                        "file_name": name,
                        "session_id": session,
                        "video_path": video.name,
                        "video_sha256": sha,
                        "frame_index": idx,
                        "time_sec": round(idx / fps, 4) if fps > 0 else "",
                        "fps": round(fps, 4),
                        "width": frame.shape[1],
                        "height": frame.shape[0],
                        "selection": selection,
                        "motion_score": round(score, 6),
                        "motion_region": region_text,
                        "extracted_at": stamp,
                    }
                )
            remaining.discard(idx)
        idx += 1
    cap.release()
    return rows


def process_video(video: Path, args: argparse.Namespace, existing: Dict[Tuple[str, int], dict]) -> List[dict]:
    sha = sha256_file(video)
    session = safe_session(args.session_id or video.stem)
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        print(f"ERROR: cannot open {video}", file=sys.stderr)
        return []
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    meta_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    cap.release()

    hoop = parse_box(args.hoop_box)
    region = motion_region(hoop, width, height, args.roi_side, args.roi_up, args.roi_down)
    scores, n_frames = compute_motion(video, region, args.analysis_width, args.diff_threshold)
    if n_frames == 0:
        print(f"ERROR: no decodable frames in {video}", file=sys.stderr)
        return []
    if meta_frames and abs(meta_frames - n_frames) > 2:
        print(f"note: container reports {meta_frames} frames, decoded {n_frames}; using decoded count")

    uni = uniform_indices(n_frames, fps, args.uniform_every_sec, args.uniform_count)
    rng = np.random.default_rng(int(sha[:8], 16) ^ args.seed)
    mot = motion_indices(scores, args.motion_count, uni, args.min_gap_frames, rng)
    wanted: Dict[int, Tuple[str, float]] = {i: ("uniform", float(scores[i])) for i in uni}
    for i in mot:
        wanted.setdefault(i, ("motion", float(scores[i])))
    if args.max_frames and len(wanted) > args.max_frames:
        keep = sorted(wanted, key=lambda i: (wanted[i][0] != "motion", -wanted[i][1]))[: args.max_frames]
        wanted = {i: wanted[i] for i in keep}
    wanted = {i: v for i, v in wanted.items() if (sha, i) not in existing}

    region_text = "full_frame" if hoop is None else ",".join(str(v) for v in region)
    rows = write_frames(video, wanted, args.out, session, sha, fps, region_text, args.jpeg_quality)
    n_uni = sum(r["selection"] == "uniform" for r in rows)
    print(
        f"{video.name}: sha256={sha[:12]} fps={fps:.2f} frames={n_frames} size={width}x{height} "
        f"region={region_text} -> wrote {len(rows)} ({n_uni} uniform, {len(rows) - n_uni} motion)"
    )
    return rows


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Sample uniform + motion-weighted frames from videos for labelling.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--video", action="append", type=Path, required=True, help="Video file (repeatable).")
    p.add_argument("--out", type=Path, required=True, help="Output folder for JPGs and frames_manifest.csv.")
    p.add_argument("--session-id", help="Session id for all videos (default: each video's file stem).")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--uniform-every-sec", type=float, default=2.0, help="One uniform frame every N seconds.")
    g.add_argument("--uniform-count", type=int, help="Exactly N evenly spaced frames instead.")
    p.add_argument("--motion-count", type=int, default=40, help="Extra motion-weighted frames per video.")
    p.add_argument("--hoop-box", help="x1,y1,x2,y2 of the rim in decoded-frame pixels (focuses motion sampling).")
    p.add_argument("--roi-side", type=float, default=3.0, help="Motion region half-width in rim widths.")
    p.add_argument("--roi-up", type=float, default=5.0, help="Motion region extent above the rim, in rim widths.")
    p.add_argument("--roi-down", type=float, default=3.0, help="Motion region extent below the rim, in rim widths.")
    p.add_argument("--min-gap-frames", type=int, default=6, help="Minimum spacing between motion picks.")
    p.add_argument("--max-frames", type=int, help="Cap per video (motion picks kept first).")
    p.add_argument("--analysis-width", type=int, default=320, help="Downscale width for motion analysis.")
    p.add_argument("--diff-threshold", type=int, default=18, help="Gray-level change counted as motion.")
    p.add_argument("--jpeg-quality", type=int, default=95)
    p.add_argument("--seed", type=int, default=7)
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    manifest_path = args.out / MANIFEST_NAME
    existing = load_manifest(manifest_path)
    new_rows: List[dict] = []
    for video in args.video:
        if not video.exists():
            print(f"ERROR: {video} not found", file=sys.stderr)
            continue
        new_rows.extend(process_video(video, args, existing))
    write_header = not manifest_path.exists()
    with manifest_path.open("a", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=MANIFEST_FIELDS)
        if write_header:
            writer.writeheader()
        writer.writerows(new_rows)
    summary = {
        "new_frames": len(new_rows),
        "manifest": str(manifest_path),
        "videos": sorted({r["video_sha256"][:12] for r in new_rows}),
    }
    print(json.dumps(summary))
    return 0 if new_rows or existing else 1


if __name__ == "__main__":
    sys.exit(main())
