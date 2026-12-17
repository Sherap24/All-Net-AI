"""Evaluation metrics with Wilson and session-level cluster-bootstrap intervals.

All metrics are computed from a *joined* table with one row per evaluation unit:

* matched pair: ``label_outcome`` in OUTCOME_LABELS, ``pred_outcome`` from the pipeline;
* missed labeled attempt: ``pred_outcome == NO_PREDICTED_ATTEMPT``;
* unmatched prediction (false-positive attempt): ``label_outcome == NO_LABEL_ATTEMPT``.

``uncertain`` (and any other non-decided prediction) is never counted as a
miss: it lowers coverage and recall, it never adds to miss counts.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from src.eval.labels import OUTCOME_LABELS
from src.eval.match import DECIDED_OUTCOMES

Z_95 = 1.959963984540054
NO_PREDICTED_ATTEMPT = "no_predicted_attempt"
NO_LABEL_ATTEMPT = "no_label_attempt"
JUDGEABLE_LABELS = ("make", "miss")
PRED_TO_LABEL = {"made": "make", "missed": "miss"}
DEFAULT_BOOTSTRAP_ITERATIONS = 2000
DEFAULT_BOOTSTRAP_SEED = 20261216
RELIABILITY_BINS = 5

JOINED_COLUMNS = [
    "session_id",
    "label_attempt_id",
    "shot_id",
    "label_outcome",
    "pred_outcome",
    "pred_confidence",
    "anchor",
    "distance_s",
    "label_release_frame",
    "pred_release_frame",
    "label_release_time_s",
    "pred_release_time_s",
]

METRIC_DEFINITIONS: Dict[str, str] = {
    "attempt_precision": "matched predicted attempts / all predicted attempts",
    "attempt_recall": "matched labeled attempts (is_attempt=1) / all labeled attempts",
    "coverage": "matched attempts with a decided prediction (made|missed) / matched attempts",
    "coverage_on_judgeable": (
        "matched attempts labeled make|miss with a decided prediction / matched attempts labeled make|miss"
    ),
    "selective_accuracy": (
        "correct decisions (made=make, missed=miss) / decided predictions on matched attempts labeled make|miss"
    ),
    "false_make_rate": "predicted made / matched attempts labeled miss (uncertain stays in the denominator)",
    "false_make_rate_decided": "predicted made / matched attempts labeled miss that received a decision",
    "make_precision": "predicted made with label make / predicted made on matched attempts labeled make|miss",
    "make_recall": "predicted made / matched attempts labeled make (uncertain counts as not recalled, not as miss)",
    "miss_recall": "predicted missed / matched attempts labeled miss (uncertain counts as not recalled)",
    "make_recall_decided": "predicted made / matched attempts labeled make that received a decision",
    "miss_recall_decided": "predicted missed / matched attempts labeled miss that received a decision",
    "decided_on_not_determinable": (
        "decided predictions / matched attempts labeled not_determinable (overconfidence; every case is listed)"
    ),
}


def wilson_interval(k: int, n: int, z: float = Z_95) -> Tuple[Optional[float], Optional[float]]:
    """Wilson score interval for k successes out of n; ``(None, None)`` when n == 0."""
    if n < 0 or k < 0 or k > n:
        raise ValueError(f"invalid proportion k={k}, n={n}")
    if n == 0:
        return None, None
    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    centre = (p + z2 / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def _is_decided(pred: Any) -> bool:
    return pred in DECIDED_OUTCOMES


def metric_counts(joined: pd.DataFrame) -> Dict[str, Tuple[int, int]]:
    """Numerator and denominator for every metric in METRIC_DEFINITIONS."""
    if joined.empty:
        return {name: (0, 0) for name in METRIC_DEFINITIONS}
    lab, pred = joined["label_outcome"], joined["pred_outcome"]
    real_row = lab.ne(NO_LABEL_ATTEMPT) | pred.ne(NO_PREDICTED_ATTEMPT)
    has_pred = pred.ne(NO_PREDICTED_ATTEMPT)
    has_label = lab.ne(NO_LABEL_ATTEMPT)
    matched = has_pred & has_label
    decided = pred.isin(DECIDED_OUTCOMES)
    judgeable = lab.isin(JUDGEABLE_LABELS)
    made, missed = pred.eq("made"), pred.eq("missed")
    l_make, l_miss, l_nd = lab.eq("make"), lab.eq("miss"), lab.eq("not_determinable")
    correct = (made & l_make) | (missed & l_miss)

    def c(mask) -> int:
        return int((mask & real_row).sum())

    return {
        "attempt_precision": (c(matched), c(has_pred)),
        "attempt_recall": (c(matched), c(has_label)),
        "coverage": (c(matched & decided), c(matched)),
        "coverage_on_judgeable": (c(matched & judgeable & decided), c(matched & judgeable)),
        "selective_accuracy": (c(matched & correct), c(matched & judgeable & decided)),
        "false_make_rate": (c(matched & made & l_miss), c(matched & l_miss)),
        "false_make_rate_decided": (c(matched & made & l_miss), c(matched & l_miss & decided)),
        "make_precision": (c(matched & made & l_make), c(matched & made & judgeable)),
        "make_recall": (c(matched & made & l_make), c(matched & l_make)),
        "miss_recall": (c(matched & missed & l_miss), c(matched & l_miss)),
        "make_recall_decided": (c(matched & made & l_make), c(matched & l_make & decided)),
        "miss_recall_decided": (c(matched & missed & l_miss), c(matched & l_miss & decided)),
        "decided_on_not_determinable": (c(matched & decided & l_nd), c(matched & l_nd)),
    }


def confusion_matrix(joined: pd.DataFrame) -> Dict[str, Dict[str, int]]:
    """Label rows x prediction columns, including uncertain, not_determinable,
    missed attempts and false-positive attempts."""
    rows = list(OUTCOME_LABELS) + [NO_LABEL_ATTEMPT]
    cols = ["made", "missed", "uncertain"]
    if not joined.empty:
        extra = sorted(set(joined["pred_outcome"]) - set(cols) - {NO_PREDICTED_ATTEMPT})
        cols += extra
    cols.append(NO_PREDICTED_ATTEMPT)
    out = {r: {c: 0 for c in cols} for r in rows}
    for lab, pred in zip(joined.get("label_outcome", []), joined.get("pred_outcome", [])):
        if lab == NO_LABEL_ATTEMPT and pred == NO_PREDICTED_ATTEMPT:
            continue
        out.setdefault(lab, {c: 0 for c in cols})
        out[lab][pred] = out[lab].get(pred, 0) + 1
    return out


def cluster_bootstrap(
    per_session_counts: Sequence[Dict[str, Tuple[int, int]]],
    iterations: int = DEFAULT_BOOTSTRAP_ITERATIONS,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
    alpha: float = 0.05,
) -> Dict[str, Dict[str, Any]]:
    """Percentile CI from resampling whole sessions with replacement.

    Every metric uses the same resampled session sets, so results are
    deterministic for a given seed, iteration count and session order.
    Resamples where a metric's denominator is 0 are skipped and counted.
    Fewer than 2 sessions gives no interval (a single cluster has no spread).
    """
    names = list(METRIC_DEFINITIONS)
    s = len(per_session_counts)
    if s < 2 or iterations < 1:
        reason = "needs at least 2 sessions" if s < 2 else "iterations < 1"
        return {n: {"low": None, "high": None, "valid_resamples": 0, "note": reason} for n in names}
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, s, size=(iterations, s))
    out: Dict[str, Dict[str, Any]] = {}
    for name in names:
        k = np.array([c[name][0] for c in per_session_counts], dtype=float)
        n = np.array([c[name][1] for c in per_session_counts], dtype=float)
        kb, nb = k[idx].sum(axis=1), n[idx].sum(axis=1)
        valid = nb > 0
        if not valid.any():
            out[name] = {"low": None, "high": None, "valid_resamples": 0, "note": "denominator always 0"}
            continue
        ratios = kb[valid] / nb[valid]
        lo, hi = np.quantile(ratios, [alpha / 2, 1 - alpha / 2])
        out[name] = {
            "low": float(lo),
            "high": float(hi),
            "valid_resamples": int(valid.sum()),
            "note": None,
        }
    return out


def proportion_summary(
    counts: Dict[str, Tuple[int, int]],
    bootstrap: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Dict[str, Any]]:
    out = {}
    for name, (k, n) in counts.items():
        lo, hi = wilson_interval(k, n)
        b = (bootstrap or {}).get(name, {})
        out[name] = {
            "definition": METRIC_DEFINITIONS[name],
            "k": k,
            "n": n,
            "value": (k / n) if n else None,
            "wilson_95": [lo, hi] if n else None,
            "session_bootstrap_95": (
                [b["low"], b["high"]] if b.get("low") is not None else None
            ),
            "bootstrap_note": b.get("note"),
        }
    return out


def _judged_rows(joined: pd.DataFrame) -> pd.DataFrame:
    if joined.empty:
        return joined
    return joined[
        joined["label_outcome"].isin(JUDGEABLE_LABELS)
        & joined["pred_outcome"].ne(NO_PREDICTED_ATTEMPT)
    ]


def risk_coverage(joined: pd.DataFrame) -> Dict[str, Any]:
    """Risk-coverage curve from ``pred_confidence`` on matched attempts labeled make|miss.

    Coverage = selected decided predictions / all matched make|miss attempts;
    risk = wrong decisions / selected. Thresholds sweep the distinct confidence
    values of decided predictions from high to low. Non-decided predictions are
    never selected. AURC is the mean selective risk over the decided
    predictions ranked by confidence (max coverage below 1 when the pipeline
    abstains).
    """
    rows = _judged_rows(joined)
    total = int(len(rows))
    if total == 0:
        return {"available": False, "reason": "no matched attempts labeled make|miss", "points": []}
    dec = rows[rows["pred_outcome"].isin(DECIDED_OUTCOMES)]
    conf = pd.to_numeric(dec["pred_confidence"], errors="coerce")
    missing_conf = int(conf.isna().sum())
    dec = dec.assign(_conf=conf).dropna(subset=["_conf"])
    if dec.empty:
        reason = "no decided predictions" if missing_conf == 0 else "decided predictions lack outcome_confidence"
        return {"available": False, "reason": reason, "points": [], "n_judgeable": total}
    err = (dec["pred_outcome"].map(PRED_TO_LABEL) != dec["label_outcome"]).astype(int)
    dec = dec.assign(_err=err).sort_values("_conf", ascending=False, kind="mergesort")
    points = []
    for t in sorted(dec["_conf"].unique(), reverse=True):
        sel = dec[dec["_conf"] >= t]
        points.append(
            {
                "threshold": float(t),
                "n_selected": int(len(sel)),
                "coverage": len(sel) / total,
                "risk": float(sel["_err"].mean()),
            }
        )
    cum_risk = dec["_err"].cumsum().to_numpy() / np.arange(1, len(dec) + 1)
    return {
        "available": True,
        "n_judgeable": total,
        "n_decided_with_confidence": int(len(dec)),
        "n_decided_missing_confidence": missing_conf,
        "max_coverage": len(dec) / total,
        "aurc_decided": float(cum_risk.mean()),
        "points": points,
        "note": "outcome_confidence is a heuristic score, not a calibrated probability",
    }


def reliability(joined: pd.DataFrame, bins: int = RELIABILITY_BINS) -> Dict[str, Any]:
    """Accuracy of decided predictions by equal-width ``pred_confidence`` bin (with Wilson CI)."""
    rows = _judged_rows(joined)
    dec = rows[rows["pred_outcome"].isin(DECIDED_OUTCOMES)] if not rows.empty else rows
    if dec.empty:
        return {"available": False, "reason": "no decided predictions on make|miss labels", "bins": []}
    conf = pd.to_numeric(dec["pred_confidence"], errors="coerce")
    dec = dec.assign(_conf=conf).dropna(subset=["_conf"])
    if dec.empty:
        return {"available": False, "reason": "decided predictions lack outcome_confidence", "bins": []}
    correct = (dec["pred_outcome"].map(PRED_TO_LABEL) == dec["label_outcome"]).astype(int)
    edges = np.linspace(0.0, 1.0, bins + 1)
    which = np.clip(np.digitize(dec["_conf"].clip(0, 1), edges[1:-1], right=False), 0, bins - 1)
    out, ece = [], 0.0
    for b in range(bins):
        mask = which == b
        n = int(mask.sum())
        k = int(correct[mask].sum())
        lo, hi = wilson_interval(k, n)
        mean_conf = float(dec["_conf"][mask].mean()) if n else None
        acc = k / n if n else None
        if n:
            ece += n / len(dec) * abs(acc - mean_conf)
        out.append(
            {
                "bin_low": float(edges[b]),
                "bin_high": float(edges[b + 1]),
                "n": n,
                "mean_confidence": mean_conf,
                "accuracy": acc,
                "wilson_95": [lo, hi] if n else None,
            }
        )
    return {"available": True, "bins": out, "ece": ece, "n": int(len(dec))}


def release_error(joined: pd.DataFrame) -> Dict[str, Any]:
    """|predicted - labeled| release frame on matched pairs where both exist."""
    if joined.empty:
        return {"n": 0}
    m = joined[
        joined["label_outcome"].ne(NO_LABEL_ATTEMPT) & joined["pred_outcome"].ne(NO_PREDICTED_ATTEMPT)
    ]
    f = (pd.to_numeric(m["pred_release_frame"], errors="coerce")
         - pd.to_numeric(m["label_release_frame"], errors="coerce")).abs().dropna()
    s = (pd.to_numeric(m["pred_release_time_s"], errors="coerce")
         - pd.to_numeric(m["label_release_time_s"], errors="coerce")).abs().dropna()
    if f.empty:
        return {"n": 0}
    return {
        "n": int(len(f)),
        "median_frames": float(f.median()),
        "p90_frames": float(f.quantile(0.9)),
        "median_s": float(s.median()) if not s.empty else None,
        "p90_s": float(s.quantile(0.9)) if not s.empty else None,
    }


def decided_on_not_determinable_cases(joined: pd.DataFrame) -> List[Dict[str, Any]]:
    if joined.empty:
        return []
    m = joined[joined["label_outcome"].eq("not_determinable") & joined["pred_outcome"].isin(DECIDED_OUTCOMES)]
    return [
        {
            "session_id": r.session_id,
            "label_attempt_id": int(r.label_attempt_id),
            "shot_id": int(r.shot_id),
            "pred_outcome": r.pred_outcome,
            "pred_confidence": None if pd.isna(r.pred_confidence) else float(r.pred_confidence),
        }
        for r in m.itertuples()
    ]


def empty_joined() -> pd.DataFrame:
    return pd.DataFrame(columns=JOINED_COLUMNS)


def concat_joined(frames: Iterable[pd.DataFrame]) -> pd.DataFrame:
    frames = [f for f in frames if f is not None and not f.empty]
    if not frames:
        return empty_joined()
    return pd.concat(frames, ignore_index=True)[JOINED_COLUMNS]
