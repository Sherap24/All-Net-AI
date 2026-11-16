"""Persist session outputs to timestamped folders under sessions/."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd


class SessionStore:
    """Create and write all artifacts for one analysis run."""

    def __init__(self, base_dir: Optional[Path] = None):
        root = base_dir or Path(__file__).resolve().parents[2] / "sessions"
        self.base_dir = Path(root)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.session_dir = self.base_dir / f"session_{stamp}"
        self.session_dir.mkdir(parents=True, exist_ok=True)

    @property
    def path(self) -> Path:
        return self.session_dir

    def save_pose_keypoints(self, rows: List[Dict[str, Any]]) -> Path:
        out = self.session_dir / "pose_keypoints.csv"
        pd.DataFrame(rows).to_csv(out, index=False)
        return out

    def save_movement_path(self, rows: List[Dict[str, Any]]) -> Path:
        out = self.session_dir / "movement_path.csv"
        pd.DataFrame(rows).to_csv(out, index=False)
        return out

    def save_shot_candidates(self, rows: List[Dict[str, Any]]) -> Path:
        out = self.session_dir / "shot_candidates.csv"
        pd.DataFrame(rows).to_csv(out, index=False)
        return out

    def save_shot_attempts(self, rows: List[Dict[str, Any]]) -> Path:
        out = self.session_dir / "shot_attempts.csv"
        pd.DataFrame(rows).to_csv(out, index=False)
        return out

    def save_shot_form_metrics(self, df: pd.DataFrame) -> Path:
        out = self.session_dir / "shot_form_metrics.csv"
        df.to_csv(out, index=False)
        return out

    def save_ball_hoop_detections(
        self,
        rows: List[Dict[str, Any]],
        columns: Optional[List[str]] = None,
    ) -> Path:
        out = self.session_dir / "ball_hoop_detections.csv"
        cols = columns or [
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
        df = pd.DataFrame(rows, columns=cols) if not rows else pd.DataFrame(rows)
        if df.empty:
            df = pd.DataFrame(columns=cols)
        df.to_csv(out, index=False)
        return out

    def save_ball_tracks(self, df: pd.DataFrame) -> Path:
        out = self.session_dir / "ball_tracks.csv"
        df.to_csv(out, index=False)
        return out

    def save_shot_outcomes(self, df: pd.DataFrame) -> Path:
        out = self.session_dir / "shot_outcomes.csv"
        df.to_csv(out, index=False)
        return out

    def save_shot_review(self, df: pd.DataFrame) -> Path:
        out = self.session_dir / "shot_review.csv"
        df.to_csv(out, index=False)
        return out

    def save_metrics(self, metrics: Dict[str, Any]) -> Path:
        out = self.session_dir / "metrics.json"
        with open(out, "w", encoding="utf-8") as f:
            json.dump(metrics, f, indent=2)
        return out

    def path_for(self, filename: str) -> Path:
        return self.session_dir / filename
