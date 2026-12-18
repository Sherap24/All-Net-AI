"""Re-run only the make/miss step on a saved pipeline session, in seconds.

Uses the session's saved CSVs (shot_attempts, ball_tracks,
ball_hoop_detections, pose_keypoints), so make/miss rules can be tuned without
re-running detection (30-50 minutes per clip on a CPU).

    python scripts/rescore_outcomes.py sessions/session_X --hoop 445,93,472,106 --fps 58.978
    python scripts/rescore_outcomes.py sessions/session_X --hoop 445,93,472,106 --fps 58.978 \\
        --out rescored/shot_outcomes.csv

``--hoop`` is the confirmed rim box (x1,y1,x2,y2). ``--kind`` defaults to the
pipeline's box kind. With ``--out`` the new outcomes are saved in the same
format as the pipeline's shot_outcomes.csv.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.analysis.make_miss_detector import (  # noqa: E402
    detect_shot_outcomes,
    save_shot_outcomes,
)
from src.pipeline.run import detections_for_outcome_with_selected_hoop  # noqa: E402
from src.vision.hoop_zones import (  # noqa: E402
    HOOP_BOX_KIND_HOOP,
    HOOP_BOX_KIND_RIM,
    PIPELINE_HOOP_BOX_KIND,
)


class _Attempt:
    def __init__(self, row: dict) -> None:
        self.__dict__.update(row)


def rescore(session_dir: Path, hoop: dict, fps: float, kind: str) -> pd.DataFrame:
    shots = pd.read_csv(session_dir / "shot_attempts.csv")
    tracks = pd.read_csv(session_dir / "ball_tracks.csv")
    detections = pd.read_csv(session_dir / "ball_hoop_detections.csv")
    pose_path = session_dir / "pose_keypoints.csv"
    pose = pd.read_csv(pose_path) if pose_path.exists() else None
    attempts = [_Attempt(r) for r in shots.to_dict("records")]
    outcome_dets = detections_for_outcome_with_selected_hoop(
        detections, hoop, attempts, fps, "manual_config"
    )
    return detect_shot_outcomes(
        shots,
        tracks,
        outcome_dets,
        fps,
        manual_hoop_box=hoop,
        hoop_detection_method="manual_config",
        ball_detection_method="rfdetr",
        pose_df=pose,
        hoop_box_kind=kind,
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("session_dir", type=Path)
    ap.add_argument("--hoop", required=True, help="confirmed rim box x1,y1,x2,y2")
    ap.add_argument("--fps", required=True, type=float)
    ap.add_argument(
        "--kind",
        default=PIPELINE_HOOP_BOX_KIND,
        choices=(HOOP_BOX_KIND_RIM, HOOP_BOX_KIND_HOOP),
    )
    ap.add_argument("--out", type=Path, help="save outcomes CSV here")
    args = ap.parse_args()

    x1, y1, x2, y2 = (float(v) for v in args.hoop.split(","))
    hoop = {"x1": x1, "y1": y1, "x2": x2, "y2": y2}
    outcomes = rescore(args.session_dir, hoop, args.fps, args.kind)
    cols = ["shot_id", "release_frame", "outcome", "outcome_confidence", "make_miss_reason"]
    with pd.option_context("display.max_colwidth", 120, "display.width", 200):
        print(outcomes[cols].to_string(index=False))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        save_shot_outcomes(outcomes, args.out)
        print(f"saved {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
