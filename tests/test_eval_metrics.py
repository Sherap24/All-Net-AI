"""Wilson intervals, metric counts, confusion with uncertain, bootstrap, risk-coverage."""

from __future__ import annotations

import math

import pandas as pd
import pytest

from src.eval.metrics import (
    JOINED_COLUMNS,
    NO_LABEL_ATTEMPT,
    NO_PREDICTED_ATTEMPT,
    cluster_bootstrap,
    confusion_matrix,
    metric_counts,
    reliability,
    risk_coverage,
    wilson_interval,
)


def _joined(rows):
    """rows: (session, label_outcome, pred_outcome, confidence)."""
    out = []
    for i, (sid, lab, pred, conf) in enumerate(rows):
        out.append(
            {
                "session_id": sid,
                "label_attempt_id": None if lab == NO_LABEL_ATTEMPT else i + 1,
                "shot_id": None if pred == NO_PREDICTED_ATTEMPT else i + 1,
                "label_outcome": lab,
                "pred_outcome": pred,
                "pred_confidence": conf,
                "anchor": None,
                "distance_s": None,
                "label_release_frame": float("nan"),
                "pred_release_frame": float("nan"),
                "label_release_time_s": float("nan"),
                "pred_release_time_s": float("nan"),
            }
        )
    return pd.DataFrame(out, columns=JOINED_COLUMNS)


@pytest.mark.parametrize(
    "k,n,low,high",
    [
        (90, 100, 0.826, 0.945),
        (80, 100, 0.711, 0.867),
        (95, 200, 0.407, 0.544),
        (0, 100, 0.0, 0.037),
        (2, 100, 0.0055, 0.070),
        (100, 100, 0.963, 1.0),
    ],
)
def test_wilson_known_values(k, n, low, high):
    lo, hi = wilson_interval(k, n)
    assert lo == pytest.approx(low, abs=0.001)
    assert hi == pytest.approx(high, abs=0.001)


def test_wilson_empty_denominator_is_none_not_zero():
    assert wilson_interval(0, 0) == (None, None)


def test_wilson_rejects_impossible_counts():
    with pytest.raises(ValueError):
        wilson_interval(5, 4)


def test_uncertain_is_never_counted_as_miss():
    j = _joined(
        [
            ("s", "miss", "uncertain", 0.0),
            ("s", "miss", "missed", 0.8),
            ("s", "make", "uncertain", 0.0),
        ]
    )
    c = metric_counts(j)
    assert c["miss_recall"] == (1, 2)
    assert c["miss_recall_decided"] == (1, 1)
    assert c["make_recall"] == (0, 1)
    assert c["make_recall_decided"] == (0, 0)
    assert c["coverage"] == (1, 3)
    assert c["selective_accuracy"] == (1, 1)
    assert c["false_make_rate"] == (0, 2)


def test_confusion_matrix_includes_uncertain_not_determinable_and_unmatched():
    j = _joined(
        [
            ("s", "make", "made", 0.9),
            ("s", "make", "uncertain", 0.0),
            ("s", "miss", "made", 0.6),
            ("s", "not_determinable", "missed", 0.5),
            ("s", "not_determinable", "uncertain", 0.0),
            ("s", "make", NO_PREDICTED_ATTEMPT, float("nan")),
            ("s", NO_LABEL_ATTEMPT, "uncertain", 0.0),
        ]
    )
    cm = confusion_matrix(j)
    assert cm["make"] == {"made": 1, "missed": 0, "uncertain": 1, NO_PREDICTED_ATTEMPT: 1}
    assert cm["miss"]["made"] == 1
    assert cm["not_determinable"]["missed"] == 1
    assert cm["not_determinable"]["uncertain"] == 1
    assert cm[NO_LABEL_ATTEMPT]["uncertain"] == 1
    c = metric_counts(j)
    assert c["attempt_precision"] == (5, 6)
    assert c["attempt_recall"] == (5, 6)
    assert c["decided_on_not_determinable"] == (1, 2)
    assert c["false_make_rate"] == (1, 1)


def test_metric_counts_empty_table():
    c = metric_counts(_joined([]))
    assert all(v == (0, 0) for v in c.values())


def _session_counts():
    a = metric_counts(_joined([("a", "make", "made", 0.9), ("a", "miss", "made", 0.6)]))
    b = metric_counts(_joined([("b", "make", "made", 0.8), ("b", "miss", "missed", 0.7)]))
    c = metric_counts(_joined([("c", "make", "uncertain", 0.0), ("c", "miss", "missed", 0.9)]))
    return [a, b, c]


def test_bootstrap_is_deterministic_for_fixed_seed():
    counts = _session_counts()
    r1 = cluster_bootstrap(counts, iterations=500, seed=7)
    r2 = cluster_bootstrap(counts, iterations=500, seed=7)
    assert r1 == r2
    sa = r1["selective_accuracy"]
    assert 0.0 <= sa["low"] <= sa["high"] <= 1.0
    assert sa["valid_resamples"] == 500


def test_bootstrap_needs_two_sessions():
    r = cluster_bootstrap(_session_counts()[:1], iterations=100, seed=1)
    assert r["selective_accuracy"]["low"] is None
    assert "2 sessions" in r["selective_accuracy"]["note"]


def test_bootstrap_skips_resamples_with_zero_denominator():
    counts = _session_counts()
    r = cluster_bootstrap(counts, iterations=300, seed=3)
    # no session has a not_determinable label, so every resample has denominator 0
    assert r["decided_on_not_determinable"]["low"] is None
    assert r["decided_on_not_determinable"]["valid_resamples"] == 0


def test_risk_coverage_curve_from_confidence():
    j = _joined(
        [
            ("s", "make", "made", 0.9),
            ("s", "miss", "made", 0.6),
            ("s", "miss", "missed", 0.8),
            ("s", "make", "uncertain", 0.0),
        ]
    )
    rc = risk_coverage(j)
    assert rc["available"]
    assert rc["n_judgeable"] == 4
    assert rc["max_coverage"] == pytest.approx(0.75)
    pts = rc["points"]
    assert [p["threshold"] for p in pts] == [0.9, 0.8, 0.6]
    assert pts[0]["risk"] == 0.0 and pts[0]["coverage"] == pytest.approx(0.25)
    assert pts[-1]["risk"] == pytest.approx(1 / 3)
    assert rc["aurc_decided"] == pytest.approx((0 + 0 + 1 / 3) / 3)


def test_risk_coverage_unavailable_without_decisions():
    rc = risk_coverage(_joined([("s", "make", "uncertain", 0.0)]))
    assert rc["available"] is False
    assert reliability(_joined([("s", "make", "uncertain", 0.0)]))["available"] is False


def test_reliability_bins_sum_to_decided():
    j = _joined([("s", "make", "made", 0.95), ("s", "miss", "made", 0.15), ("s", "miss", "missed", 0.55)])
    rel = reliability(j)
    assert sum(b["n"] for b in rel["bins"]) == 3
    assert not math.isnan(rel["ece"])
