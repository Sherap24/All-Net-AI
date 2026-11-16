from src.analysis.shot_detector import GroupedShotAttempt
from src.reporting.shot_review import build_shot_review_table, compute_review_window


def _attempt(shot_id: int, start_frame: int, peak_frame: int, end_frame: int) -> GroupedShotAttempt:
    return GroupedShotAttempt(
        shot_id=shot_id,
        start_frame=start_frame,
        peak_frame=peak_frame,
        end_frame=end_frame,
        start_time_sec=start_frame / 30.0,
        end_time_sec=end_frame / 30.0,
        duration_sec=(end_frame - start_frame) / 30.0,
        shooting_side="right",
        max_confidence=0.8,
        average_confidence=0.7,
        max_elbow_angle=170.0,
        upward_wrist_motion=True,
        arm_extended=True,
        candidate_count=5,
        notes="test",
    )


def test_compute_review_window_clamps_to_video_bounds():
    attempt = _attempt(1, start_frame=3, peak_frame=8, end_frame=12)
    clip_start, clip_end = compute_review_window(attempt, fps=30.0, total_frames=20)
    assert clip_start == 0
    assert clip_end == 19


def test_build_shot_review_table_includes_manual_review_columns():
    attempt = _attempt(2, start_frame=30, peak_frame=36, end_frame=42)
    df = build_shot_review_table([attempt], outcomes_df=None, fps=30.0, total_frames=120)
    row = df.iloc[0]
    assert row["shot_id"] == 2
    assert row["clip_filename"] == "shot_002.mp4"
    assert row["manual_attempt_label"] == ""
    assert row["manual_outcome_label"] == ""
    assert row["manual_release_frame"] == ""
