"""Label schema validation, NaN handling, splits."""

from __future__ import annotations

import math

import pandas as pd
import pytest

from src.eval.labels import (
    LABEL_COLUMNS,
    LabelValidationError,
    assign_split,
    empty_splits,
    freeze_splits,
    load_attempt_labels,
    load_splits,
    next_attempt_id,
    save_attempt_labels,
    save_splits,
    validate_session_id,
)

SHA = "a" * 64


def _row(**over):
    row = {
        "attempt_id": 1,
        "video_file": "SYNTHETIC_test_video.mp4",
        "video_sha256": SHA,
        "release_frame": 60,
        "rim_cross_frame": 90,
        "release_time_s": "",
        "rim_cross_time_s": "",
        "is_attempt": 1,
        "outcome_label": "make",
        "shot_type": "swish",
        "net_present": 1,
        "camera_position": "side",
        "orientation": "landscape",
        "fps": 30,
        "labeler": "tester",
        "label_source": "manual_label",
        "notes": "",
    }
    row.update(over)
    return row


def _write(tmp_path, rows):
    path = tmp_path / "attempts.csv"
    pd.DataFrame(rows, columns=LABEL_COLUMNS).to_csv(path, index=False)
    return path


def test_roundtrip_fills_times_and_keeps_missing_as_nan(tmp_path):
    rows = [
        _row(),
        _row(attempt_id=2, release_frame=300, rim_cross_frame="", outcome_label="not_determinable",
             shot_type="unknown", net_present=""),
    ]
    df = load_attempt_labels(_write(tmp_path, rows))
    assert df.loc[0, "release_time_s"] == pytest.approx(2.0)
    assert df.loc[0, "rim_cross_time_s"] == pytest.approx(3.0)
    assert math.isnan(df.loc[1, "rim_cross_frame"])
    assert math.isnan(df.loc[1, "rim_cross_time_s"])
    assert math.isnan(df.loc[1, "net_present"])
    assert isinstance(df.loc[1, "notes"], float) and math.isnan(df.loc[1, "notes"])
    out = tmp_path / "saved" / "attempts.csv"
    save_attempt_labels(df, out)
    again = load_attempt_labels(out)
    assert math.isnan(again.loc[1, "rim_cross_frame"])
    assert list(again.columns) == LABEL_COLUMNS
    saved = pd.read_csv(out, dtype=str, keep_default_na=False)
    assert saved.loc[1, "rim_cross_frame"] == ""
    assert saved.loc[1, "net_present"] == ""
    assert math.isnan(again.loc[1, "net_present"])


def test_time_only_label_derives_frame(tmp_path):
    df = load_attempt_labels(_write(tmp_path, [_row(release_frame="", release_time_s=2.0)]))
    assert df.loc[0, "release_frame"] == 60


def test_missing_required_values_are_rejected_not_zeroed(tmp_path):
    with pytest.raises(LabelValidationError) as e:
        load_attempt_labels(_write(tmp_path, [_row(fps=""), _row(attempt_id=2, labeler="")]))
    msg = str(e.value)
    assert "fps" in msg and "labeler" in msg


def test_no_anchor_is_rejected(tmp_path):
    with pytest.raises(LabelValidationError, match="needs release_frame or rim_cross_frame"):
        load_attempt_labels(_write(tmp_path, [_row(release_frame="", rim_cross_frame="")]))


def test_bad_enums_and_contradictions(tmp_path):
    rows = [
        _row(outcome_label="made"),
        _row(attempt_id=2, camera_position="drone"),
        _row(attempt_id=3, outcome_label="miss", shot_type="swish"),
        _row(attempt_id=4, outcome_label="make", shot_type="airball"),
        _row(attempt_id=5, is_attempt=0, outcome_label="make"),
        _row(attempt_id=6, rim_cross_frame=10, release_frame=60),
        _row(attempt_id=7, is_attempt=1, outcome_label=""),
        _row(attempt_id=8, release_frame=-3),
        _row(attempt_id=9, label_source="pipeline"),
    ]
    with pytest.raises(LabelValidationError) as e:
        load_attempt_labels(_write(tmp_path, rows))
    text = " ".join(e.value.errors)
    for needle in (
        "outcome_label='made'",
        "camera_position='drone'",
        "swish contradicts outcome_label=miss",
        "airball contradicts outcome_label=make",
        "is_attempt=0 cannot have outcome_label=make",
        "before release_frame",
        "outcome_label is required",
        "non-negative integer",
        "label_source='pipeline'",
    ):
        assert needle in text, needle


def test_duplicate_ids_mixed_videos_and_fps(tmp_path):
    rows = [_row(), _row(video_file="other.mp4", fps=60)]
    with pytest.raises(LabelValidationError) as e:
        load_attempt_labels(_write(tmp_path, rows))
    text = " ".join(e.value.errors)
    assert "duplicate attempt_id" in text
    assert "exactly one video_file" in text
    assert "fps differs" in text


def test_time_disagreeing_with_frame_is_rejected(tmp_path):
    with pytest.raises(LabelValidationError, match="disagrees"):
        load_attempt_labels(_write(tmp_path, [_row(release_time_s=9.0)]))


def test_non_numeric_frame_is_rejected(tmp_path):
    with pytest.raises(LabelValidationError, match="not a number"):
        load_attempt_labels(_write(tmp_path, [_row(release_frame="abc")]))


def test_missing_columns_rejected(tmp_path):
    p = tmp_path / "attempts.csv"
    pd.DataFrame([{"attempt_id": 1}]).to_csv(p, index=False)
    with pytest.raises(LabelValidationError, match="missing columns"):
        load_attempt_labels(p)


def test_not_an_attempt_row_is_allowed_without_outcome(tmp_path):
    df = load_attempt_labels(
        _write(tmp_path, [_row(is_attempt=0, outcome_label="", shot_type="", release_frame=100, rim_cross_frame="")])
    )
    assert df.loc[0, "is_attempt"] == 0
    assert isinstance(df.loc[0, "outcome_label"], float) and math.isnan(df.loc[0, "outcome_label"])


def test_next_attempt_id():
    assert next_attempt_id(pd.DataFrame(columns=LABEL_COLUMNS)) == 1
    assert next_attempt_id(pd.DataFrame({"attempt_id": [1, 4]})) == 5


def test_session_id_validation():
    assert validate_session_id("court1_2026-12-20")
    for bad in ("", "../x", "a b", "-x", None):
        with pytest.raises(ValueError):
            validate_session_id(bad)


def test_splits_roundtrip_and_overlap_rejected(tmp_path):
    s = assign_split(empty_splits(), "a", "train")
    s = assign_split(s, "b", "test")
    save_splits(tmp_path, s)
    loaded = load_splits(tmp_path)
    assert loaded["splits"]["test"] == ["b"] and loaded["frozen"] is False
    bad = empty_splits()
    bad["splits"]["train"] = ["x"]
    bad["splits"]["test"] = ["x"]
    with pytest.raises(LabelValidationError, match="both"):
        save_splits(tmp_path, bad)


def test_frozen_test_split_cannot_change():
    s = assign_split(empty_splits(), "t1", "test")
    s = assign_split(s, "tr1", "train")
    frozen = freeze_splits(s)
    assert frozen["frozen"] and frozen["frozen_at"]
    with pytest.raises(ValueError, match="frozen"):
        assign_split(frozen, "tr1", "test")
    with pytest.raises(ValueError, match="frozen"):
        assign_split(frozen, "t1", "val")
    assert assign_split(frozen, "tr1", "val")["splits"]["val"] == ["tr1"]
    with pytest.raises(ValueError, match="empty test"):
        freeze_splits(empty_splits())


def test_missing_splits_file_loads_empty(tmp_path):
    s = load_splits(tmp_path)
    assert s["frozen"] is False and all(v == [] for v in s["splits"].values())
