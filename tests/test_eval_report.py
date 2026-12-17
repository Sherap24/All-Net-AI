"""End-to-end evaluation on SYNTHETIC labels and SYNTHETIC pipeline folders.

Nothing here is real ground truth; the data only exercises the harness.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from src.eval.labels import (
    LABEL_COLUMNS,
    assign_split,
    empty_splits,
    freeze_splits,
    save_attempt_labels,
    save_session_meta,
    save_splits,
)
from src.eval.report import EvaluationSetupError, evaluate, render_markdown, to_jsonable

ROOT = Path(__file__).resolve().parents[1]
FPS = 30.0
SHA_A, SHA_B = "a" * 64, "b" * 64


def _label_rows(sha, specs):
    rows = []
    for i, (release, rim, outcome) in enumerate(specs, start=1):
        rows.append(
            {
                "attempt_id": i, "video_file": "SYNTHETIC.mp4", "video_sha256": sha,
                "release_frame": release, "rim_cross_frame": rim, "release_time_s": None,
                "rim_cross_time_s": None, "is_attempt": 1, "outcome_label": outcome,
                "shot_type": "unknown", "net_present": None, "camera_position": "side",
                "orientation": "landscape", "fps": FPS, "labeler": "synthetic",
                "label_source": "manual_label", "notes": "SYNTHETIC test data",
            }
        )
    return pd.DataFrame(rows, columns=LABEL_COLUMNS)


def _pipeline_dir(path, sha, shots, frames=3000, fps=FPS):
    """shots: (shot_id, release_frame, outcome, outcome_frame, confidence)."""
    path.mkdir(parents=True)
    pd.DataFrame({"shot_id": [s[0] for s in shots], "peak_frame": [s[1] for s in shots]}).to_csv(
        path / "shot_attempts.csv", index=False
    )
    pd.DataFrame(
        {
            "shot_id": [s[0] for s in shots], "release_frame": [s[1] for s in shots],
            "outcome": [s[2] for s in shots], "outcome_frame": [s[3] for s in shots],
            "outcome_confidence": [s[4] for s in shots], "make_miss_reason": ["synthetic"] * len(shots),
        }
    ).to_csv(path / "shot_outcomes.csv", index=False)
    (path / "metrics.json").write_text(
        json.dumps({"frames_processed": frames, "duration_sec": frames / fps, "hoop_review": {"video_id": sha}})
    )


@pytest.fixture
def workspace(tmp_path):
    labels = tmp_path / "labels"
    # session A: 3 attempts (make, miss, miss). Pipeline: made(correct), made(false make), uncertain, + 1 false-positive attempt
    save_attempt_labels(_label_rows(SHA_A, [(100, 130, "make"), (400, 430, "miss"), (700, 730, "miss")]),
                        labels / "sess_a" / "attempts.csv")
    _pipeline_dir(tmp_path / "pipe_a", SHA_A, [
        (1, 98, "made", 131, 0.9),
        (2, 398, "made", 432, 0.6),
        (3, 702, "uncertain", 702, 0.0),
        (4, 2000, "uncertain", 2000, 0.0),
    ])
    # session B: 2 attempts (make, not_determinable). Pipeline: missed(wrong), missed on not_determinable
    save_attempt_labels(_label_rows(SHA_B, [(200, 230, "make"), (500, 530, "not_determinable")]),
                        labels / "sess_b" / "attempts.csv")
    _pipeline_dir(tmp_path / "pipe_b", SHA_B, [
        (1, 200, "missed", 232, 0.7),
        (2, 499, "missed", 528, 0.5),
    ])
    save_session_meta(labels, "sess_a", {"session_id": "sess_a", "pipeline_session_dir": str(tmp_path / "pipe_a")})
    save_session_meta(labels, "sess_b", {"session_id": "sess_b", "pipeline_session_dir": "pipe_b"})
    splits = assign_split(assign_split(empty_splits(), "sess_a", "test"), "sess_b", "test")
    save_splits(labels, freeze_splits(splits))
    return tmp_path, labels


def test_full_evaluation_counts(workspace):
    _, labels = workspace
    report, joined = evaluate(labels, "test", bootstrap_iterations=200)
    m = report["metrics"]
    assert report["dataset"]["n_sessions"] == 2
    assert report["dataset"]["n_labeled_attempts"] == 5
    assert report["dataset"]["n_predicted_attempts"] == 6
    assert report["dataset"]["n_matched"] == 5
    assert (m["attempt_precision"]["k"], m["attempt_precision"]["n"]) == (5, 6)
    assert (m["attempt_recall"]["k"], m["attempt_recall"]["n"]) == (5, 5)
    assert (m["coverage"]["k"], m["coverage"]["n"]) == (4, 5)
    assert (m["selective_accuracy"]["k"], m["selective_accuracy"]["n"]) == (1, 3)
    assert (m["false_make_rate"]["k"], m["false_make_rate"]["n"]) == (1, 2)
    assert (m["miss_recall"]["k"], m["miss_recall"]["n"]) == (0, 2)
    assert (m["make_recall"]["k"], m["make_recall"]["n"]) == (1, 2)
    assert (m["decided_on_not_determinable"]["k"], m["decided_on_not_determinable"]["n"]) == (1, 1)
    assert len(report["decided_on_not_determinable_cases"]) == 1
    cm = report["confusion_matrix"]
    assert cm["miss"]["uncertain"] == 1 and cm["miss"]["made"] == 1
    assert cm["no_label_attempt"]["uncertain"] == 1
    assert m["selective_accuracy"]["wilson_95"][0] is not None
    assert m["selective_accuracy"]["session_bootstrap_95"] is not None
    assert report["risk_coverage"]["available"]


def test_report_is_json_serialisable_and_markdown_states_policy(workspace):
    _, labels = workspace
    report, _ = evaluate(labels, "test", bootstrap_iterations=50)
    json.dumps(to_jsonable(report), allow_nan=False)
    md = render_markdown(report)
    assert "Uncertainty policy" in md and "never counted as a miss" in md
    assert "sess_a" in md and "sess_b" in md and "Wilson" in md


def test_evaluation_is_deterministic(workspace):
    _, labels = workspace
    r1, _ = evaluate(labels, "test", bootstrap_iterations=100, bootstrap_seed=5)
    r2, _ = evaluate(labels, "test", bootstrap_iterations=100, bootstrap_seed=5)
    r1.pop("generated_at"), r2.pop("generated_at")
    assert to_jsonable(r1) == to_jsonable(r2)


def test_missing_mapping_is_an_error_not_a_guess(workspace):
    _, labels = workspace
    meta = labels / "sess_b" / "meta.json"
    meta.unlink()
    with pytest.raises(EvaluationSetupError, match="no pipeline_session_dir"):
        evaluate(labels, "test")
    report, _ = evaluate(labels, "test", pipeline_dirs={"sess_b": str(workspace[0] / "pipe_b")},
                         bootstrap_iterations=10)
    assert report["dataset"]["n_sessions"] == 2


def test_wrong_video_hash_is_rejected(workspace):
    tmp, labels = workspace
    (tmp / "pipe_a" / "metrics.json").write_text(
        json.dumps({"frames_processed": 3000, "duration_sec": 100, "hoop_review": {"video_id": SHA_B}})
    )
    with pytest.raises(EvaluationSetupError, match="different video"):
        evaluate(labels, "test")


def test_empty_split_is_an_error(workspace):
    _, labels = workspace
    with pytest.raises(EvaluationSetupError, match="no labeled sessions"):
        evaluate(labels, "val")


def test_labels_beyond_processed_frames_are_excluded_and_reported(workspace):
    tmp, labels = workspace
    (tmp / "pipe_a" / "metrics.json").write_text(
        json.dumps({"frames_processed": 500, "duration_sec": 500 / FPS, "hoop_review": {"video_id": SHA_A}})
    )
    report, _ = evaluate(labels, "test", bootstrap_iterations=10)
    a = next(s for s in report["per_session"] if s["session_id"] == "sess_a")
    assert a["n_labels_excluded_out_of_range"] == 1 and a["excluded_label_attempt_ids"] == [3]
    assert report["dataset"]["n_labels_excluded_out_of_range"] == 1
    assert any("excluded" in w for w in report["warnings"])


def test_cli_writes_report(workspace, tmp_path):
    tmp, labels = workspace
    out = tmp_path / "out" / "eval.json"
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "evaluate.py"), "--labels", str(labels),
         "--split", "test", "--out", str(out), "--bootstrap", "50"],
        capture_output=True, text=True, cwd=str(ROOT),
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(out.read_text())
    assert data["dataset"]["split"] == "test" and data["metrics"]["attempt_recall"]["n"] == 5
    assert out.with_name("eval_rows.csv").exists()
    assert "Uncertainty policy" in proc.stdout


def test_cli_reports_setup_errors_without_traceback(tmp_path):
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "evaluate.py"), "--labels", str(tmp_path), "--split", "test",
         "--out", str(tmp_path / "x.json")],
        capture_output=True, text=True, cwd=str(ROOT),
    )
    assert proc.returncode == 2 and "evaluation not run" in proc.stderr
    assert "Traceback" not in proc.stderr
