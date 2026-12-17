"""Matching edge cases and prediction loading."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.eval.match import NO_OUTCOME, build_predictions, match_attempts


def _labels(rows):
    """rows: (attempt_id, release_time_s, rim_time_s)."""
    return pd.DataFrame(rows, columns=["attempt_id", "release_time_s", "rim_cross_time_s"])


def _preds(rows):
    """rows: (shot_id, release_time_s, rim_time_s)."""
    return pd.DataFrame(rows, columns=["shot_id", "pred_release_time_s", "pred_rim_time_s"])


NAN = np.nan


def test_empty_inputs():
    r = match_attempts(_labels([]), _preds([]))
    assert r.pairs.empty and r.unmatched_label_ids == [] and r.unmatched_shot_ids == []
    r = match_attempts(_labels([(1, 1.0, 2.0)]), _preds([]))
    assert r.unmatched_label_ids == [1]
    r = match_attempts(_labels([]), _preds([(1, 1.0, 2.0)]))
    assert r.unmatched_shot_ids == [1]


def test_rim_tolerance_boundary_is_inclusive():
    labels = _labels([(1, 1.0, 5.0)])
    inside = match_attempts(labels, _preds([(1, 1.0, 5.5)]), rim_tol_s=0.5)
    assert len(inside.pairs) == 1 and inside.pairs.iloc[0]["anchor"] == "rim"
    outside = match_attempts(labels, _preds([(1, 1.0, 5.5001)]), rim_tol_s=0.5)
    assert outside.pairs.empty
    assert outside.unmatched_label_ids == [1] and outside.unmatched_shot_ids == [1]


def test_release_fallback_when_prediction_has_no_rim_time():
    r = match_attempts(_labels([(1, 10.0, 11.0)]), _preds([(1, 10.9, NAN)]), release_tol_s=1.0)
    assert len(r.pairs) == 1 and r.pairs.iloc[0]["anchor"] == "release"
    far = match_attempts(_labels([(1, 10.0, 11.0)]), _preds([(1, 11.1, NAN)]), release_tol_s=1.0)
    assert far.pairs.empty


def test_release_fallback_when_label_has_no_rim_time():
    r = match_attempts(_labels([(1, 10.0, NAN)]), _preds([(1, 10.2, 12.0)]))
    assert r.pairs.iloc[0]["anchor"] == "release"


def test_rim_anchor_wins_over_release_when_both_exist():
    # release times are 5 s apart (no match) but rim times agree
    r = match_attempts(_labels([(1, 1.0, 5.0)]), _preds([(1, 6.0, 5.2)]))
    assert len(r.pairs) == 1 and r.pairs.iloc[0]["anchor"] == "rim"


def test_missing_anchors_never_match():
    r = match_attempts(_labels([(1, NAN, NAN)]), _preds([(1, NAN, NAN)]))
    assert r.pairs.empty


def test_duplicate_predictions_only_one_matches():
    labels = _labels([(1, 1.0, 5.0)])
    preds = _preds([(1, 1.0, 5.3), (2, 1.0, 5.1)])
    r = match_attempts(labels, preds)
    assert len(r.pairs) == 1
    assert int(r.pairs.iloc[0]["shot_id"]) == 2
    assert r.unmatched_shot_ids == [1]


def test_one_prediction_cannot_serve_two_labels():
    labels = _labels([(1, 1.0, 5.0), (2, 1.5, 5.4)])
    preds = _preds([(1, 1.2, 5.2)])
    r = match_attempts(labels, preds)
    assert len(r.pairs) == 1
    assert len(r.unmatched_label_ids) == 1


def test_greedy_prefers_smallest_gap_globally():
    # pred 1 is within tolerance of both labels but closer to label 2
    labels = _labels([(1, 0.0, 5.0), (2, 0.0, 5.4)])
    preds = _preds([(1, 0.0, 5.35), (2, 0.0, 4.6)])
    r = match_attempts(labels, preds)
    pairs = {(int(a), int(b)) for a, b in zip(r.pairs["label_attempt_id"], r.pairs["shot_id"])}
    assert pairs == {(2, 1), (1, 2)}


def test_deterministic_tie_break_by_ids():
    labels = _labels([(1, 0.0, 5.0)])
    preds = _preds([(7, 0.0, 5.2), (3, 0.0, 4.8)])
    r1 = match_attempts(labels, preds)
    r2 = match_attempts(labels, preds.iloc[::-1].reset_index(drop=True))
    assert int(r1.pairs.iloc[0]["shot_id"]) == int(r2.pairs.iloc[0]["shot_id"]) == 3


def test_invalid_tolerance_and_duplicate_ids_rejected():
    with pytest.raises(ValueError):
        match_attempts(_labels([(1, 0.0, 1.0)]), _preds([(1, 0.0, 1.0)]), rim_tol_s=0)
    with pytest.raises(ValueError):
        match_attempts(_labels([(1, 0.0, 1.0), (1, 2.0, 3.0)]), _preds([]))
    with pytest.raises(ValueError):
        match_attempts(_labels([]), _preds([(4, 0.0, 1.0), (4, 2.0, 3.0)]))


def test_build_predictions_rim_time_only_for_decided_outcomes():
    attempts = pd.DataFrame({"shot_id": [1, 2, 3], "peak_frame": [100, 200, 300]})
    outcomes = pd.DataFrame(
        {
            "shot_id": [1, 2],
            "release_frame": [100, 200],
            "outcome": ["made", "uncertain"],
            "outcome_frame": [140, 200],
            "outcome_confidence": [0.8, 0.0],
            "make_miss_reason": ["made: x", "uncertain: y"],
        }
    )
    p = build_predictions(attempts, outcomes, fps=50.0).set_index("shot_id")
    assert p.loc[1, "pred_rim_time_s"] == pytest.approx(2.8)
    assert np.isnan(p.loc[2, "pred_rim_frame"])
    assert p.loc[2, "pred_release_time_s"] == pytest.approx(4.0)
    assert p.loc[2, "pred_outcome"] == "uncertain"
    assert p.loc[3, "pred_outcome"] == NO_OUTCOME
    assert p.loc[3, "pred_release_frame"] == 300


def test_build_predictions_empty():
    p = build_predictions(pd.DataFrame(), pd.DataFrame(), fps=30.0)
    assert p.empty
    assert "pred_outcome" in p.columns
