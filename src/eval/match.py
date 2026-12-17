"""Load pipeline predictions and match them one-to-one to labeled attempts.

Anchor policy (documented in every report):

* Rim anchor (primary): label ``rim_cross_frame`` vs predicted ``outcome_frame``,
  tolerance ``rim_tol_s`` (default 0.5 s). The pipeline sets ``outcome_frame``
  to a rim event only for decided outcomes: the first rim-plane crossing for
  ``made`` and the first frame below rim height near the hoop for ``missed``.
  For ``uncertain`` it is just the release frame, so it is not used as a rim
  time.
* Release anchor (fallback): label ``release_frame`` vs predicted
  ``release_frame`` (the grouped attempt's pose peak frame), tolerance
  ``release_tol_s`` (default 1.0 s). Used when either side lacks a rim time.

Each (label, prediction) pair uses the rim anchor when both rim times exist,
otherwise the release anchor when both release times exist, otherwise the pair
cannot match. Pairs within tolerance (inclusive) are assigned greedily in order
of distance divided by that pair's tolerance (raw distance, then ids, break
ties), each label and prediction used at most once.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

DEFAULT_RIM_TOL_S = 0.5
DEFAULT_RELEASE_TOL_S = 1.0
DECIDED_OUTCOMES = ("made", "missed")
NO_OUTCOME = "no_outcome"
_TIE_EPS = 1e-9

PREDICTION_COLUMNS = [
    "shot_id",
    "pred_release_frame",
    "pred_rim_frame",
    "pred_release_time_s",
    "pred_rim_time_s",
    "pred_outcome",
    "pred_outcome_confidence",
    "make_miss_reason",
]


@dataclass
class PredictionSet:
    session_dir: Path
    predictions: pd.DataFrame
    fps: Optional[float]
    fps_source: str
    frames_processed: Optional[int]
    video_id: Optional[str]
    warnings: List[str] = field(default_factory=list)


def _num(value: Any) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return np.nan
    return out if math.isfinite(out) else np.nan


def _read_csv(path: Path) -> pd.DataFrame:
    if not path.exists() or path.stat().st_size == 0:
        return pd.DataFrame()
    try:
        return pd.read_csv(path)
    except pd.errors.EmptyDataError:
        return pd.DataFrame()


def _session_fps(metrics: Dict[str, Any]) -> Tuple[Optional[float], str]:
    for key in ("capture_fps", "fps", "video_fps"):
        v = _num(metrics.get(key))
        if v > 0:
            return v, f"metrics.json:{key}"
    frames, dur = _num(metrics.get("frames_processed")), _num(metrics.get("duration_sec"))
    if frames > 0 and dur > 0:
        return frames / dur, "metrics.json:frames_processed/duration_sec"
    return None, "unavailable"


def build_predictions(
    attempts_df: pd.DataFrame,
    outcomes_df: pd.DataFrame,
    fps: Optional[float],
) -> pd.DataFrame:
    """One row per predicted attempt with anchor frames/times and outcome.

    Every row in ``shot_attempts.csv`` is a predicted attempt. An attempt with
    no outcome row gets ``pred_outcome = "no_outcome"`` (never a miss).
    """
    shot_ids: List[int] = []
    if not attempts_df.empty and "shot_id" in attempts_df.columns:
        shot_ids.extend(int(s) for s in attempts_df["shot_id"].dropna())
    if not outcomes_df.empty and "shot_id" in outcomes_df.columns:
        shot_ids.extend(int(s) for s in outcomes_df["shot_id"].dropna())
    shot_ids = sorted(set(shot_ids))
    for name, df in (("shot_attempts", attempts_df), ("shot_outcomes", outcomes_df)):
        if not df.empty and "shot_id" in df.columns and df["shot_id"].duplicated().any():
            raise ValueError(f"{name} has duplicate shot_id rows")
    att = (
        attempts_df.set_index("shot_id")
        if not attempts_df.empty and "shot_id" in attempts_df.columns
        else pd.DataFrame()
    )
    out = (
        outcomes_df.set_index("shot_id")
        if not outcomes_df.empty and "shot_id" in outcomes_df.columns
        else pd.DataFrame()
    )
    rows = []
    for sid in shot_ids:
        a = att.loc[sid] if sid in att.index else None
        o = out.loc[sid] if sid in out.index else None
        release = _num(o.get("release_frame")) if o is not None else np.nan
        if math.isnan(release) and a is not None:
            release = _num(a.get("peak_frame"))
        outcome = str(o.get("outcome")).strip() if o is not None and not pd.isna(o.get("outcome")) else NO_OUTCOME
        rim = _num(o.get("outcome_frame")) if o is not None and outcome in DECIDED_OUTCOMES else np.nan
        conf = _num(o.get("outcome_confidence")) if o is not None else np.nan
        reason = o.get("make_miss_reason") if o is not None else np.nan
        rows.append(
            {
                "shot_id": sid,
                "pred_release_frame": release,
                "pred_rim_frame": rim,
                "pred_release_time_s": release / fps if fps and not math.isnan(release) else np.nan,
                "pred_rim_time_s": rim / fps if fps and not math.isnan(rim) else np.nan,
                "pred_outcome": outcome,
                "pred_outcome_confidence": conf,
                "make_miss_reason": reason,
            }
        )
    return pd.DataFrame(rows, columns=PREDICTION_COLUMNS)


def load_predictions(session_dir: Path, fallback_fps: Optional[float] = None) -> PredictionSet:
    """Read ``shot_attempts.csv``, ``shot_outcomes.csv`` and ``metrics.json`` from a session folder."""
    session_dir = Path(session_dir)
    if not session_dir.is_dir():
        raise FileNotFoundError(f"pipeline session folder not found: {session_dir}")
    warnings: List[str] = []
    metrics: Dict[str, Any] = {}
    mpath = session_dir / "metrics.json"
    if mpath.exists():
        with open(mpath, encoding="utf-8") as f:
            metrics = json.load(f)
    else:
        warnings.append("metrics.json missing")
    if not (session_dir / "shot_attempts.csv").exists():
        warnings.append("shot_attempts.csv missing")
    fps, fps_source = _session_fps(metrics)
    if fps is None and fallback_fps:
        fps, fps_source = float(fallback_fps), "label fps (pipeline fps unavailable)"
        warnings.append("pipeline fps unavailable; used label fps")
    attempts = _read_csv(session_dir / "shot_attempts.csv")
    outcomes = _read_csv(session_dir / "shot_outcomes.csv")
    preds = build_predictions(attempts, outcomes, fps)
    frames = metrics.get("frames_processed")
    video_id = (metrics.get("hoop_review") or {}).get("video_id") or metrics.get("video_sha256")
    return PredictionSet(
        session_dir=session_dir,
        predictions=preds,
        fps=fps,
        fps_source=fps_source,
        frames_processed=int(frames) if frames is not None and not pd.isna(frames) else None,
        video_id=video_id,
        warnings=warnings,
    )


@dataclass
class MatchResult:
    pairs: pd.DataFrame  # label_attempt_id, shot_id, anchor, distance_s, tolerance_s
    unmatched_label_ids: List[int]
    unmatched_shot_ids: List[int]


def match_attempts(
    labels: pd.DataFrame,
    predictions: pd.DataFrame,
    rim_tol_s: float = DEFAULT_RIM_TOL_S,
    release_tol_s: float = DEFAULT_RELEASE_TOL_S,
) -> MatchResult:
    """Greedy one-to-one matching of labeled attempts to predicted attempts.

    ``labels`` needs ``attempt_id``, ``release_time_s``, ``rim_cross_time_s``
    (only real attempts should be passed). ``predictions`` needs ``shot_id``,
    ``pred_release_time_s``, ``pred_rim_time_s``.
    """
    if rim_tol_s <= 0 or release_tol_s <= 0:
        raise ValueError("tolerances must be positive")
    label_ids = [int(x) for x in labels["attempt_id"]] if not labels.empty else []
    shot_ids = [int(x) for x in predictions["shot_id"]] if not predictions.empty else []
    if len(set(label_ids)) != len(label_ids):
        raise ValueError("duplicate label attempt_id")
    if len(set(shot_ids)) != len(shot_ids):
        raise ValueError("duplicate predicted shot_id")

    candidates = []
    for _, lab in labels.iterrows():
        l_rim, l_rel = _num(lab.get("rim_cross_time_s")), _num(lab.get("release_time_s"))
        for _, pred in predictions.iterrows():
            p_rim, p_rel = _num(pred.get("pred_rim_time_s")), _num(pred.get("pred_release_time_s"))
            if not math.isnan(l_rim) and not math.isnan(p_rim):
                anchor, dist, tol = "rim", abs(l_rim - p_rim), rim_tol_s
            elif not math.isnan(l_rel) and not math.isnan(p_rel):
                anchor, dist, tol = "release", abs(l_rel - p_rel), release_tol_s
            else:
                continue
            if dist <= tol + _TIE_EPS:
                candidates.append(
                    (dist / tol, dist, int(lab["attempt_id"]), int(pred["shot_id"]), anchor, tol)
                )
    candidates.sort(key=lambda c: (round(c[0], 12), round(c[1], 12), c[2], c[3]))

    used_l, used_p, rows = set(), set(), []
    for _, dist, lid, sid, anchor, tol in candidates:
        if lid in used_l or sid in used_p:
            continue
        used_l.add(lid)
        used_p.add(sid)
        rows.append(
            {"label_attempt_id": lid, "shot_id": sid, "anchor": anchor, "distance_s": dist, "tolerance_s": tol}
        )
    pairs = pd.DataFrame(rows, columns=["label_attempt_id", "shot_id", "anchor", "distance_s", "tolerance_s"])
    return MatchResult(
        pairs=pairs,
        unmatched_label_ids=[i for i in label_ids if i not in used_l],
        unmatched_shot_ids=[i for i in shot_ids if i not in used_p],
    )
