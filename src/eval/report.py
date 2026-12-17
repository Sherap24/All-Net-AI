"""Assemble an evaluation report (JSON + short Markdown) for one labeled split."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from src.eval.labels import (
    SPLIT_NAMES,
    attempts_path,
    list_labeled_sessions,
    load_attempt_labels,
    load_session_meta,
    load_splits,
    resolve_repo_path,
)
from src.eval.match import (
    DEFAULT_RELEASE_TOL_S,
    DEFAULT_RIM_TOL_S,
    PredictionSet,
    load_predictions,
    match_attempts,
)
from src.eval.metrics import (
    DEFAULT_BOOTSTRAP_ITERATIONS,
    DEFAULT_BOOTSTRAP_SEED,
    JOINED_COLUMNS,
    METRIC_DEFINITIONS,
    NO_LABEL_ATTEMPT,
    NO_PREDICTED_ATTEMPT,
    cluster_bootstrap,
    concat_joined,
    confusion_matrix,
    decided_on_not_determinable_cases,
    metric_counts,
    proportion_summary,
    release_error,
    reliability,
    risk_coverage,
)

REPORT_SCHEMA_VERSION = 1
ALL_SPLIT = "all"

MATCHING_POLICY = (
    "One-to-one greedy matching. Rim anchor when both sides have a rim time: labeled "
    "rim_cross_frame vs predicted outcome_frame of made/missed outcomes (made: first rim-plane "
    "crossing; missed: first frame below rim height near the hoop), tolerance rim_tol_s. "
    "Otherwise release anchor: labeled release_frame vs predicted release_frame (pose peak "
    "frame of the grouped attempt), tolerance release_tol_s. Uncertain predictions only have "
    "a release anchor. Pairs are assigned in order of distance/tolerance. Frame indices on both "
    "sides are converted to seconds with the label fps."
)

UNCERTAINTY_POLICY = (
    "Ground truth is manual labels only (label_source=manual_label). Pipeline outputs other than "
    "made/missed (uncertain, no_outcome) are a separate category: never counted as a miss or a "
    "make; they lower coverage and make/miss recall. Labels of not_determinable are excluded from "
    "selective accuracy and reported separately; every decided prediction on them is listed. "
    "Labeled attempts outside the pipeline's processed frame range are excluded and counted. "
    "Every proportion has a 95% Wilson interval (assumes independent attempts) and, with 2+ "
    "sessions, a 95% session-level cluster-bootstrap percentile interval."
)


class EvaluationSetupError(ValueError):
    """The requested evaluation cannot run honestly (missing mapping, wrong video, empty split)."""


@dataclass
class SessionSource:
    session_id: str
    labels: pd.DataFrame
    meta: Dict[str, Any]
    pipeline_dir: Path


def select_sessions(labels_root: Path, split: str) -> Tuple[List[str], Dict[str, Any]]:
    splits = load_splits(labels_root)
    if split == ALL_SPLIT:
        return list_labeled_sessions(labels_root), splits
    if split not in SPLIT_NAMES:
        raise EvaluationSetupError(f"split must be one of {SPLIT_NAMES + (ALL_SPLIT,)}")
    return list(splits["splits"][split]), splits


def resolve_sources(
    labels_root: Path,
    session_ids: List[str],
    pipeline_dirs: Optional[Dict[str, str]] = None,
) -> List[SessionSource]:
    """Load labels and the explicit pipeline-folder mapping for each session.

    The mapping comes from ``pipeline_dirs`` (command line) first, then
    ``labels/<session_id>/meta.json:pipeline_session_dir``. Missing mappings
    are an error; nothing is guessed.
    """
    pipeline_dirs = pipeline_dirs or {}
    problems: List[str] = []
    sources: List[SessionSource] = []
    for sid in session_ids:
        apath = attempts_path(labels_root, sid)
        if not apath.exists():
            problems.append(f"{sid}: {apath} not found")
            continue
        labels = load_attempt_labels(apath)
        meta = load_session_meta(labels_root, sid)
        raw_dir = pipeline_dirs.get(sid) or meta.get("pipeline_session_dir")
        pdir = resolve_repo_path(raw_dir, labels_root)
        if pdir is None:
            problems.append(f"{sid}: no pipeline_session_dir (set it in meta.json or pass --sessions {sid}=<dir>)")
            continue
        if not pdir.is_dir():
            problems.append(f"{sid}: pipeline folder {pdir} does not exist")
            continue
        sources.append(SessionSource(sid, labels, meta, pdir))
    if problems:
        raise EvaluationSetupError("; ".join(problems))
    return sources


def _anchor_frames(row: pd.Series) -> List[float]:
    return [row[c] for c in ("release_frame", "rim_cross_frame") if not math.isnan(row[c])]


def evaluate_session(
    source: SessionSource,
    preds: PredictionSet,
    rim_tol_s: float,
    release_tol_s: float,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Match one session and build its joined rows plus bookkeeping."""
    sid = source.session_id
    labels = source.labels
    warnings = list(preds.warnings)

    label_fps = float(labels["fps"].iloc[0]) if not labels.empty else None
    fps = label_fps or preds.fps or (source.meta.get("fps") or None)
    if fps is None:
        raise EvaluationSetupError(f"{sid}: no fps available from labels, meta or pipeline")
    if label_fps and preds.fps and abs(preds.fps - label_fps) / label_fps > 0.01:
        warnings.append(f"pipeline fps {preds.fps:.3f} ({preds.fps_source}) differs from label fps {label_fps:.3f}")

    label_sha = None
    if not labels.empty and labels["video_sha256"].notna().any():
        label_sha = str(labels["video_sha256"].dropna().iloc[0])
    label_sha = label_sha or source.meta.get("video_sha256")
    if label_sha and preds.video_id and label_sha != preds.video_id:
        raise EvaluationSetupError(
            f"{sid}: pipeline folder {source.pipeline_dir} was produced from a different video "
            f"(sha256 {preds.video_id[:12]}... vs labels {label_sha[:12]}...)"
        )
    if not (label_sha and preds.video_id):
        warnings.append("video identity not verified (sha256 missing on labels or pipeline side)")

    attempts = labels[labels["is_attempt"] == 1].copy()
    n_non_attempts = int((labels["is_attempt"] == 0).sum()) if not labels.empty else 0
    excluded: List[int] = []
    if preds.frames_processed is not None and not attempts.empty:
        keep = attempts.apply(lambda r: all(f < preds.frames_processed for f in _anchor_frames(r)), axis=1)
        excluded = [int(i) for i in attempts.loc[~keep, "attempt_id"]]
        attempts = attempts[keep]
    if excluded:
        warnings.append(
            f"{len(excluded)} labeled attempt(s) beyond the {preds.frames_processed} processed frames were excluded"
        )
    if preds.frames_processed is None:
        warnings.append("frames_processed unknown; all labels assumed inside the processed range")

    pred = preds.predictions.copy()
    pred["pred_release_time_s"] = pred["pred_release_frame"] / fps
    pred["pred_rim_time_s"] = pred["pred_rim_frame"] / fps
    lab = attempts.copy()
    lab["release_time_s"] = lab["release_frame"] / fps
    lab["rim_cross_time_s"] = lab["rim_cross_frame"] / fps

    result = match_attempts(lab, pred, rim_tol_s=rim_tol_s, release_tol_s=release_tol_s)
    lab_by_id = lab.set_index("attempt_id")
    pred_by_id = pred.set_index("shot_id")
    rows = []
    for p in result.pairs.itertuples():
        lr, pr = lab_by_id.loc[p.label_attempt_id], pred_by_id.loc[p.shot_id]
        rows.append(_joined_row(sid, p.label_attempt_id, p.shot_id, lr, pr, p.anchor, p.distance_s))
    for lid in result.unmatched_label_ids:
        rows.append(_joined_row(sid, lid, None, lab_by_id.loc[lid], None, None, None))
    for pid in result.unmatched_shot_ids:
        rows.append(_joined_row(sid, None, pid, None, pred_by_id.loc[pid], None, None))
    joined = pd.DataFrame(rows, columns=JOINED_COLUMNS)

    info = {
        "session_id": sid,
        "pipeline_session_dir": str(source.pipeline_dir),
        "video_file": (labels["video_file"].dropna().iloc[0] if not labels.empty else source.meta.get("video_file")),
        "video_sha256": label_sha,
        "label_fps": label_fps,
        "pipeline_fps": preds.fps,
        "pipeline_fps_source": preds.fps_source,
        "frames_processed": preds.frames_processed,
        "n_labeled_attempts": int(len(attempts)),
        "n_labeled_non_attempts": n_non_attempts,
        "n_labels_excluded_out_of_range": len(excluded),
        "excluded_label_attempt_ids": excluded,
        "n_predicted_attempts": int(len(pred)),
        "n_matched": int(len(result.pairs)),
        "matches_by_anchor": result.pairs["anchor"].value_counts().to_dict() if not result.pairs.empty else {},
        "labelers": sorted(labels["labeler"].dropna().unique().tolist()) if not labels.empty else [],
        "label_sources": sorted(labels["label_source"].dropna().unique().tolist()) if not labels.empty else [],
        "camera_positions": sorted(labels["camera_position"].dropna().unique().tolist()) if not labels.empty else [],
        "orientations": sorted(labels["orientation"].dropna().unique().tolist()) if not labels.empty else [],
        "warnings": warnings,
    }
    return joined, info


def _joined_row(sid, lid, pid, lr, pr, anchor, dist) -> Dict[str, Any]:
    return {
        "session_id": sid,
        "label_attempt_id": lid,
        "shot_id": pid,
        "label_outcome": lr["outcome_label"] if lr is not None else NO_LABEL_ATTEMPT,
        "pred_outcome": pr["pred_outcome"] if pr is not None else NO_PREDICTED_ATTEMPT,
        "pred_confidence": pr["pred_outcome_confidence"] if pr is not None else float("nan"),
        "anchor": anchor,
        "distance_s": dist,
        "label_release_frame": lr["release_frame"] if lr is not None else float("nan"),
        "pred_release_frame": pr["pred_release_frame"] if pr is not None else float("nan"),
        "label_release_time_s": lr["release_time_s"] if lr is not None else float("nan"),
        "pred_release_time_s": pr["pred_release_time_s"] if pr is not None else float("nan"),
    }


def evaluate(
    labels_root: Path,
    split: str,
    pipeline_dirs: Optional[Dict[str, str]] = None,
    rim_tol_s: float = DEFAULT_RIM_TOL_S,
    release_tol_s: float = DEFAULT_RELEASE_TOL_S,
    bootstrap_iterations: int = DEFAULT_BOOTSTRAP_ITERATIONS,
    bootstrap_seed: int = DEFAULT_BOOTSTRAP_SEED,
) -> Tuple[Dict[str, Any], pd.DataFrame]:
    """Evaluate every session in ``split``; returns (report dict, joined table)."""
    labels_root = Path(labels_root)
    session_ids, splits = select_sessions(labels_root, split)
    if not session_ids:
        raise EvaluationSetupError(
            f"no labeled sessions in split {split!r} (see {labels_root / 'splits.json'})"
        )
    sources = resolve_sources(labels_root, session_ids, pipeline_dirs)

    joined_parts, infos, per_session_counts = [], [], []
    for src in sources:
        preds = load_predictions(src.pipeline_dir)
        joined, info = evaluate_session(src, preds, rim_tol_s, release_tol_s)
        counts = metric_counts(joined)
        info["metrics"] = {name: {"k": k, "n": n, "value": (k / n) if n else None} for name, (k, n) in counts.items()}
        joined_parts.append(joined)
        infos.append(info)
        per_session_counts.append(counts)

    joined = concat_joined(joined_parts)
    pooled = metric_counts(joined)
    boot = cluster_bootstrap(per_session_counts, bootstrap_iterations, bootstrap_seed)
    warnings = [f"{i['session_id']}: {w}" for i in infos for w in i["warnings"]]
    if split == ALL_SPLIT:
        warnings.append("split=all mixes train/val/test sessions; this is not a held-out evaluation")
    elif split == "test" and not splits.get("frozen"):
        warnings.append("test split is not frozen; freeze it before tuning any threshold")

    report = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dataset": {
            "labels_root": str(labels_root),
            "split": split,
            "split_method": "session-level split from labels/splits.json",
            "splits_frozen": bool(splits.get("frozen")),
            "splits_frozen_at": splits.get("frozen_at"),
            "sessions": [i["session_id"] for i in infos],
            "n_sessions": len(infos),
            "n_labeled_attempts": sum(i["n_labeled_attempts"] for i in infos),
            "n_labeled_non_attempts": sum(i["n_labeled_non_attempts"] for i in infos),
            "n_labels_excluded_out_of_range": sum(i["n_labels_excluded_out_of_range"] for i in infos),
            "n_predicted_attempts": sum(i["n_predicted_attempts"] for i in infos),
            "n_matched": sum(i["n_matched"] for i in infos),
            "ground_truth": "manual labels (label_source=manual_label)",
        },
        "matching": {
            "policy": MATCHING_POLICY,
            "rim_tol_s": rim_tol_s,
            "release_tol_s": release_tol_s,
        },
        "uncertainty_policy": UNCERTAINTY_POLICY,
        "bootstrap": {
            "unit": "session",
            "iterations": bootstrap_iterations,
            "seed": bootstrap_seed,
            "interval": "percentile 2.5-97.5",
        },
        "metrics": proportion_summary(pooled, boot),
        "confusion_matrix": confusion_matrix(joined),
        "decided_on_not_determinable_cases": decided_on_not_determinable_cases(joined),
        "risk_coverage": risk_coverage(joined),
        "reliability": reliability(joined),
        "release_error": release_error(joined),
        "per_session": infos,
        "warnings": warnings,
    }
    return report, joined


def to_jsonable(obj: Any) -> Any:
    """Recursively convert numpy scalars and NaN/inf to JSON-safe values (NaN -> null)."""
    if isinstance(obj, dict):
        return {str(k): to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(v) for v in obj]
    if hasattr(obj, "item") and not isinstance(obj, (str, bytes)):
        try:
            obj = obj.item()
        except (ValueError, AttributeError):
            pass
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    if isinstance(obj, Path):
        return str(obj)
    return obj


def _fmt_pct(v: Optional[float]) -> str:
    return "n/a" if v is None else f"{100 * v:.1f}%"


def _fmt_ci(ci: Optional[List[Optional[float]]]) -> str:
    if not ci or ci[0] is None:
        return "n/a"
    return f"{100 * ci[0]:.1f}-{100 * ci[1]:.1f}%"


def render_markdown(report: Dict[str, Any]) -> str:
    ds = report["dataset"]
    lines = [
        f"# Evaluation: split `{ds['split']}`",
        "",
        f"- Sessions ({ds['n_sessions']}): {', '.join(ds['sessions'])}",
        f"- Split method: {ds['split_method']}; frozen: {ds['splits_frozen']}",
        f"- Labeled attempts: {ds['n_labeled_attempts']} "
        f"(non-attempt rows: {ds['n_labeled_non_attempts']}, excluded out of range: "
        f"{ds['n_labels_excluded_out_of_range']})",
        f"- Predicted attempts: {ds['n_predicted_attempts']}; matched: {ds['n_matched']}",
        f"- Ground truth: {ds['ground_truth']}",
        f"- Matching: rim +/-{report['matching']['rim_tol_s']} s, release +/-{report['matching']['release_tol_s']} s. "
        + report["matching"]["policy"],
        "",
        "| metric | k / n | value | Wilson 95% | session bootstrap 95% |",
        "|---|---|---|---|---|",
    ]
    for name, m in report["metrics"].items():
        lines.append(
            f"| {name} | {m['k']} / {m['n']} | {_fmt_pct(m['value'])} | {_fmt_ci(m['wilson_95'])} | "
            f"{_fmt_ci(m['session_bootstrap_95'])} |"
        )
    lines += ["", "Metric definitions:"]
    lines += [f"- {k}: {v}" for k, v in METRIC_DEFINITIONS.items()]
    cm = report["confusion_matrix"]
    cols = list(next(iter(cm.values())).keys()) if cm else []
    lines += ["", "Confusion matrix (rows = label, columns = prediction):", "",
              "| label \\ pred | " + " | ".join(cols) + " |", "|---" * (len(cols) + 1) + "|"]
    for r, vals in cm.items():
        lines.append(f"| {r} | " + " | ".join(str(vals.get(c, 0)) for c in cols) + " |")
    rc = report["risk_coverage"]
    lines += ["", "Risk-coverage: " + (
        f"max coverage {_fmt_pct(rc['max_coverage'])}, AURC(decided) {rc['aurc_decided']:.3f}"
        if rc.get("available") else f"not available ({rc.get('reason')})"
    )]
    nd = report["decided_on_not_determinable_cases"]
    if nd:
        lines.append(f"Decided on not_determinable labels: {len(nd)} case(s) listed in the JSON report.")
    lines += ["", "Uncertainty policy: " + report["uncertainty_policy"]]
    lines.append(
        f"Bootstrap: {report['bootstrap']['iterations']} resamples of whole sessions, seed {report['bootstrap']['seed']}."
    )
    if report["warnings"]:
        lines += ["", "Warnings:"] + [f"- {w}" for w in report["warnings"]]
    return "\n".join(lines) + "\n"
