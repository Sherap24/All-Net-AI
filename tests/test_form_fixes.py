"""Phase 2 regression tests: knee flexion, follow-through, tags, body-scale thresholds."""

from __future__ import annotations

import math
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from src.analysis.form_analyzer import analyze_shot_form, summarize_form_metrics
from src.analysis.movement_tracker import MovementSummary
from src.analysis.pose_metrics import compute_session_metrics
from src.analysis.shot_detector import ShotCandidate, ShotDetector, group_shot_candidates
from src.reporting.session_report import build_summary_text
from src.vision.pose_tracker import FramePose, LandmarkPoint, PoseTracker

FPS = 30.0


# --------------------------------------------------------------------------
# Pose tracker: true knee flexion vs legacy thigh inclination
# --------------------------------------------------------------------------


class _Lm:
    def __init__(self, x, y, vis=0.9):
        self.x, self.y, self.z, self.visibility = x, y, 0.0, vis


def _lms(layout, ankle_vis=0.9):
    pts = [_Lm(0.5, 0.5, 0.0) for _ in range(33)]
    for idx, (x, y) in layout.items():
        pts[idx] = _Lm(x, y, ankle_vis if idx in (27, 28) else 0.9)
    return SimpleNamespace(landmark=pts)


# 200x200 frame: left hip (80,80), knee (100,100), ankle (80,120) -> 90 deg at knee.
# The legacy "knee angle" (thigh vs downward vertical at the knee) is 135 deg.
SQUAT = {
    0: (0.5, 0.1), 11: (0.4, 0.2), 12: (0.6, 0.2), 13: (0.35, 0.3), 14: (0.65, 0.3),
    15: (0.3, 0.4), 16: (0.7, 0.4), 23: (0.4, 0.4), 24: (0.6, 0.4),
    25: (0.5, 0.5), 26: (0.6, 0.6), 27: (0.4, 0.6), 28: (0.6, 0.8),
}


class _FixedPose:
    def __init__(self, layout, ankle_vis=0.9):
        self._lms = _lms(layout, ankle_vis)

    def process(self, rgb):
        return SimpleNamespace(pose_landmarks=self._lms)

    def close(self):
        pass


def _tracked(layout, ankle_vis=0.9):
    t = PoseTracker(full_pose=_FixedPose(layout, ankle_vis), enable_roi_retry=False)
    return t.process(0, np.zeros((200, 200, 3), np.uint8))


def test_knee_flexion_is_true_hip_knee_ankle_angle_and_legacy_value_is_kept():
    pose = _tracked(SQUAT)
    assert pose.left_knee_flexion_deg == pytest.approx(90.0, abs=1e-6)
    # Legacy column unchanged; it is thigh inclination, now also exposed by name.
    assert pose.left_knee_angle == pytest.approx(135.0, abs=1e-6)
    assert pose.left_thigh_inclination_deg == pytest.approx(pose.left_knee_angle)
    # Right leg straight and vertical: flexion 180, legacy thigh value 180.
    assert pose.right_knee_flexion_deg == pytest.approx(180.0, abs=1e-6)
    row = pose.to_flat_dict()
    for col in (
        "left_knee_flexion_deg",
        "right_knee_flexion_deg",
        "left_thigh_inclination_deg",
        "right_thigh_inclination_deg",
        "left_knee_angle",
        "left_ankle_x",
        "left_ankle_vis",
    ):
        assert col in row
    assert row["left_knee_flexion_deg"] == pytest.approx(90.0, abs=1e-6)


def test_knee_flexion_is_none_when_ankle_not_visible():
    pose = _tracked(SQUAT, ankle_vis=0.1)
    assert pose.left_knee_flexion_deg is None and pose.right_knee_flexion_deg is None
    assert pose.left_knee_angle == pytest.approx(135.0, abs=1e-6)


def test_ankles_do_not_change_tracking_quality():
    # Guard: quality stays the mean visibility of the original 11 landmarks.
    pose = _tracked(SQUAT, ankle_vis=0.0)
    assert pose.tracking_quality == pytest.approx(0.9)


def test_undetected_frame_has_no_tracking_quality_instead_of_zero():
    row = FramePose(frame_index=3, detected=False).to_flat_dict()
    assert row["tracking_quality"] is None


# --------------------------------------------------------------------------
# Form analyzer helpers
# --------------------------------------------------------------------------


def _row(
    frame,
    *,
    detected=True,
    torso=40.0,
    wrist_above=40.0,
    wrist_vis=0.9,
    hips=True,
    center_x=100.0,
    elbow=150.0,
    knee_angle=None,
    knee_flex=None,
):
    if not detected:
        return {"frame_index": frame, "detected": 0}
    sy = 100.0
    row = {
        "frame_index": frame,
        "detected": 1,
        "body_center_x": center_x,
        "body_center_y": sy + torso,
        "right_elbow_angle": elbow,
        "left_elbow_angle": None,
        "right_knee_angle": knee_angle,
        "left_knee_angle": None,
        "right_knee_flexion_deg": knee_flex,
        "left_knee_flexion_deg": None,
    }
    pts = {
        "nose": (100.0, sy - 0.3 * torso, 0.9),
        "left_shoulder": (95.0, sy, 0.9),
        "right_shoulder": (105.0, sy, 0.9),
        "right_elbow": (108.0, sy - wrist_above / 2, 0.9),
        "right_wrist": (110.0, sy - wrist_above, wrist_vis),
        "left_hip": (95.0, sy + torso, 0.9 if hips else 0.0),
        "right_hip": (105.0, sy + torso, 0.9 if hips else 0.0),
    }
    for name, (x, y, v) in pts.items():
        row[f"{name}_x"], row[f"{name}_y"], row[f"{name}_vis"] = x, y, v
    return row


def _shot(shot_id, start, release, end):
    return {
        "shot_id": shot_id,
        "start_frame": start,
        "peak_frame": release,
        "end_frame": end,
        "shooting_side": "right",
        "max_confidence": 0.8,
    }


def _analyze(rows, shots):
    return analyze_shot_form(pd.DataFrame(rows), pd.DataFrame(shots), FPS)


# --------------------------------------------------------------------------
# Follow-through: missing pose is not zero
# --------------------------------------------------------------------------


def test_follow_through_is_nan_when_pose_missing_right_after_release():
    rows = [_row(i) for i in range(11)] + [_row(11, detected=False)]
    out = _analyze(rows, [_shot(1, 0, 10, 10)]).iloc[0]
    assert math.isnan(out["follow_through_duration_sec"])
    assert out["follow_through_status"] == "pose_missing_after_release"


def test_follow_through_is_nan_when_wrist_landmark_missing_after_release():
    rows = [_row(i) for i in range(11)] + [_row(11, wrist_vis=0.1)]
    out = _analyze(rows, [_shot(1, 0, 10, 10)]).iloc[0]
    assert math.isnan(out["follow_through_duration_sec"])


def test_follow_through_is_nan_when_release_is_last_frame():
    rows = [_row(i) for i in range(11)]
    out = _analyze(rows, [_shot(1, 0, 10, 10)]).iloc[0]
    assert math.isnan(out["follow_through_duration_sec"])


def test_follow_through_zero_only_when_wrist_observed_below_threshold():
    rows = [_row(i) for i in range(11)] + [_row(11, wrist_above=-10.0)]
    out = _analyze(rows, [_shot(1, 0, 10, 10)]).iloc[0]
    assert out["follow_through_duration_sec"] == 0.0
    assert out["follow_through_status"] == "observed_end"


def test_follow_through_cut_by_pose_loss_is_marked_lower_bound():
    rows = [_row(i) for i in range(14)] + [_row(14, detected=False)]
    out = _analyze(rows, [_shot(1, 0, 10, 10)]).iloc[0]
    assert out["follow_through_duration_sec"] == pytest.approx(3 / FPS, abs=1e-3)
    assert out["follow_through_status"] == "pose_lost_lower_bound"


def test_avg_follow_through_skips_missing_values():
    rows = [_row(i) for i in range(11)] + [_row(11, detected=False)]
    rows += [_row(i) for i in range(20, 34)] + [_row(34, wrist_above=-10.0)]
    form = _analyze(rows, [_shot(1, 0, 10, 10), _shot(2, 20, 30, 30)])
    summary = summarize_form_metrics(form)
    # Shot 1 is unknown (not 0.0); shot 2 is 3 frames above the shoulder.
    assert summary["avg_follow_through_sec"] == pytest.approx(0.1, abs=1e-3)


# --------------------------------------------------------------------------
# Knee flexion per shot
# --------------------------------------------------------------------------


def test_knee_flexion_min_is_reported_alongside_legacy_thigh_value():
    rows = [
        _row(i, knee_angle=ka, knee_flex=kf)
        for i, (ka, kf) in enumerate([(170, 150), (160, 120), (175, 140)] * 3)
    ]
    rows += [_row(9), _row(10), _row(11, wrist_above=-10.0)]
    out = _analyze(rows, [_shot(1, 0, 10, 10)]).iloc[0]
    assert out["knee_flexion_min_deg"] == pytest.approx(120.0)
    assert out["knee_bend_min_angle_deg"] == pytest.approx(160.0)
    assert out["thigh_inclination_min_deg"] == pytest.approx(160.0)


def test_knee_flexion_min_is_nan_for_legacy_pose_csv_without_flexion_columns():
    rows = [_row(i, knee_angle=160.0) for i in range(12)]
    df = pd.DataFrame(rows).drop(columns=["right_knee_flexion_deg", "left_knee_flexion_deg"])
    out = analyze_shot_form(df, pd.DataFrame([_shot(1, 0, 10, 10)]), FPS).iloc[0]
    assert math.isnan(out["knee_flexion_min_deg"])
    assert out["knee_bend_min_angle_deg"] == pytest.approx(160.0)


# --------------------------------------------------------------------------
# Non-discriminative tags are descriptive, not coaching
# --------------------------------------------------------------------------


def test_deprecated_tags_move_out_of_coaching_tags():
    # High wrist, straight elbow, legacy "low loading" knee, long follow-through.
    rows = [_row(i, wrist_above=40.0, elbow=170.0, knee_angle=170.0) for i in range(26)]
    rows.append(_row(26, wrist_above=-10.0))
    out = _analyze(rows, [_shot(1, 0, 10, 10)]).iloc[0]
    for tag in (
        "high_release",
        "strong_elbow_extension",
        "limited_knee_loading",
        "stable_follow_through",
    ):
        assert tag not in out["feedback_tags"]
        assert tag in out["descriptive_tags"]
    assert out["knee_bend_category"] == "low loading"  # kept, descriptive only
    summary = summarize_form_metrics(pd.DataFrame([out]))
    assert summary["high_release_count"] == 1
    assert summary["limited_knee_loading_count"] == 1
    assert "descriptive" in summary["form_tag_note"]


def test_release_method_is_pose_proxy_on_every_row_and_empty_schema():
    rows = [_row(i) for i in range(12)] + [_row(30, detected=False)]
    form = _analyze(rows, [_shot(1, 0, 10, 10), _shot(2, 25, 30, 30)])
    assert list(form["release_method"]) == ["pose_proxy", "pose_proxy"]
    empty = analyze_shot_form(pd.DataFrame(rows), pd.DataFrame(), FPS)
    for col in (
        "release_method",
        "knee_flexion_min_deg",
        "thigh_inclination_min_deg",
        "descriptive_tags",
        "follow_through_status",
        "threshold_basis",
    ):
        assert col in empty.columns


# --------------------------------------------------------------------------
# Body-scale thresholds instead of raw pixels
# --------------------------------------------------------------------------


def test_follow_through_threshold_scales_with_torso():
    # Wrist 10 px above shoulder: above the old 5 px margin, but below the
    # body-scaled margin for a 200 px torso (5 px * 200 / 40 = 25 px).
    rows = [_row(i, torso=200.0, wrist_above=10.0) for i in range(14)]
    rows.append(_row(14, torso=200.0, wrist_above=-10.0))
    out = _analyze(rows, [_shot(1, 0, 10, 10)]).iloc[0]
    assert out["follow_through_duration_sec"] == 0.0
    assert out["threshold_basis"] == "torso_scaled"
    assert out["torso_length_px"] == pytest.approx(200.0)


def test_follow_through_threshold_falls_back_to_pixels_without_body_scale():
    rows = [_row(i, hips=False, wrist_above=10.0) for i in range(14)]
    rows.append(_row(14, hips=False, wrist_above=-10.0))
    out = _analyze(rows, [_shot(1, 0, 10, 10)]).iloc[0]
    assert out["follow_through_duration_sec"] == pytest.approx(3 / FPS, abs=1e-3)
    assert out["threshold_basis"] == "px_fallback"
    assert math.isnan(out["torso_length_px"])


def test_drift_tag_threshold_scales_with_torso():
    big = [_row(i, torso=200.0, center_x=100.0) for i in range(5)]
    big += [_row(i, torso=200.0, center_x=130.0) for i in range(5, 12)]
    out = _analyze(big, [_shot(1, 0, 10, 10)]).iloc[0]
    assert out["body_drift_x_px"] == pytest.approx(30.0)
    assert "body_drift" not in out["feedback_tags"]
    assert out["body_drift_x_torso"] == pytest.approx(0.15)

    ref = [_row(i, torso=40.0, center_x=100.0) for i in range(5)]
    ref += [_row(i, torso=40.0, center_x=130.0) for i in range(5, 12)]
    out = _analyze(ref, [_shot(1, 0, 10, 10)]).iloc[0]
    assert "body_drift_right" in out["feedback_tags"]


def _detector_pose(frame, wrist_above, torso=40.0, hips=True):
    sy = 300.0
    lm = {
        "nose": LandmarkPoint(200.0, sy - 0.3 * torso, 0.0, 0.9),
        "left_shoulder": LandmarkPoint(190.0, sy, 0.0, 0.9),
        "right_shoulder": LandmarkPoint(210.0, sy, 0.0, 0.9),
        "right_elbow": LandmarkPoint(215.0, sy - 5.0, 0.0, 0.9),
        "right_wrist": LandmarkPoint(220.0, sy - wrist_above, 0.0, 0.9),
        "left_hip": LandmarkPoint(190.0, sy + torso, 0.0, 0.9 if hips else 0.0),
        "right_hip": LandmarkPoint(210.0, sy + torso, 0.0, 0.9 if hips else 0.0),
    }
    return FramePose(
        frame_index=frame, detected=True, landmarks=lm, right_elbow_angle=170.0, tracking_quality=0.9
    )


def _run_detector(torso, hips=True):
    det = ShotDetector()
    for i, above in enumerate([0.0, 2.5, 5.0, 7.5, 10.0]):
        det.update(_detector_pose(i, above, torso=torso, hips=hips))
    return det.candidates


def test_shot_detector_thresholds_match_legacy_at_reference_scale():
    cands = _run_detector(torso=40.0)
    assert [c.frame_index for c in cands] == [3, 4]
    assert {c.threshold_basis for c in cands} == {"torso_scaled"}
    assert "threshold_basis" in cands[0].to_dict()


def test_shot_detector_thresholds_scale_with_large_torso():
    # Same pixel motion on a player 5x larger is not a shot-like arm raise.
    assert _run_detector(torso=200.0) == []


def test_shot_detector_falls_back_to_pixels_without_body_scale():
    cands = _run_detector(torso=200.0, hips=False)
    assert [c.frame_index for c in cands] == [3, 4]
    assert {c.threshold_basis for c in cands} == {"px_fallback"}


def test_grouped_attempt_times_are_none_without_fps():
    cand = ShotCandidate(10, "right", 0.8, True, True, True, 170.0)
    g = group_shot_candidates([cand], fps=0.0)[0].to_dict()
    assert g["start_time_sec"] is None and g["duration_sec"] is None


# --------------------------------------------------------------------------
# Session metrics: missing is not zero
# --------------------------------------------------------------------------


def test_session_metrics_tracking_quality_none_without_detections():
    poses = [FramePose(frame_index=i, detected=False) for i in range(3)]
    m = compute_session_metrics(poses, MovementSummary(), [], [], FPS, 1.0).to_dict()
    assert m["tracking_quality"] is None
    assert m["average_knee_angle_deg"] is None
    assert m["average_knee_flexion_deg"] is None


def test_session_metrics_unknown_rate_and_duration_are_none():
    m = compute_session_metrics([], MovementSummary(), [], [], 0.0, 1.0).to_dict()
    assert m["pose_detection_rate"] is None
    assert m["duration_sec"] is None


def test_session_metrics_knee_averages_skip_missing_values():
    a = FramePose(0, True, left_knee_flexion_deg=100.0, left_knee_angle=150.0, tracking_quality=0.8)
    b = FramePose(1, True, right_knee_flexion_deg=None, right_knee_angle=170.0, tracking_quality=0.6)
    m = compute_session_metrics([a, b], MovementSummary(), [], [], FPS, 1.0).to_dict()
    assert m["average_knee_flexion_deg"] == pytest.approx(100.0)
    assert m["average_thigh_inclination_deg"] == pytest.approx(160.0)
    assert m["average_knee_angle_deg"] == pytest.approx(160.0)
    assert m["tracking_quality"] == pytest.approx(0.7)


# --------------------------------------------------------------------------
# Text report does not present descriptive tags as coaching
# --------------------------------------------------------------------------


def test_report_labels_deprecated_tags_as_descriptive_and_missing_as_na():
    rows = [_row(i, wrist_above=40.0, elbow=170.0, knee_angle=170.0) for i in range(11)]
    rows.append(_row(11, detected=False))
    form = _analyze(rows, [_shot(1, 0, 10, 10)])
    text = build_summary_text(
        {"shot_cooldown_sec": 1.0}, [], [], "s", form_metrics=form,
        form_summary=summarize_form_metrics(form),
    )
    assert "High-release tags:" not in text
    assert "Descriptive" in text and "not coaching" in text
    shot_line = next(l for l in text.splitlines() if "Shot #1 @" in l)
    assert "nan" not in shot_line.lower()
    assert "follow-through=n/a" in shot_line
    assert "Knee angles use a vertical proxy without ankle landmarks." not in text


def test_shot_detector_wrist_history_does_not_span_pose_gaps():
    # A low wrist seen before a long pose gap must not pair with a raised wrist
    # seen afterwards to fake upward motion (stale history bug).
    det = ShotDetector()
    det.update(_detector_pose(0, 0.0))
    det.update(_detector_pose(1, 0.0))
    # Pose lost for 300 frames, then the wrist is held high and still.
    for i in range(301, 304):
        det.update(_detector_pose(i, 10.0))
    assert all(not c.upward_wrist_motion for c in det.candidates)


def test_shot_detector_wrist_history_still_sees_contiguous_rise():
    det = ShotDetector()
    for i, above in enumerate([0.0, 2.5, 5.0, 7.5, 10.0]):
        det.update(_detector_pose(100 + i, above))
    assert any(c.upward_wrist_motion for c in det.candidates)
