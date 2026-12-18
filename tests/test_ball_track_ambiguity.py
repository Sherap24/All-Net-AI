"""P0-b: rejected jumps and interpolation stay visible from the tracker through
outcome classification."""

import pandas as pd

from outcome_helpers import (
    FPS,
    FRAME_SIZE,
    STRAIGHT_THROUGH,
    ball_detections,
    densify,
    evaluate,
)
from src.analysis.ball_tracker import summarize_ball_tracks, track_ball


def _in_zone_frames(path, start=101):
    return [
        start + i
        for i, (x, y) in enumerate(path)
        if 453.8 <= x <= 491.2 and 90.9 <= y <= 130.8
    ]


def test_rejected_jump_row_flags_reconcile_with_summary():
    path = [(100 + 2 * i, 100.0) for i in range(8)]
    dets = ball_detections(path, extra=[(103, 700.0, 400.0), (106, 20.0, 450.0)])
    tracks = track_ball(dets, FPS, frame_size=FRAME_SIZE)
    stats = summarize_ball_tracks(tracks)

    assert int(tracks["rejected_jump"].sum()) == 2
    assert stats["rejected_ball_jumps"] == 2
    assert set(tracks.loc[tracks["rejected_jump"] == 1, "frame_index"]) == {103, 106}
    # A rejected detection is never usable as an observed track point.
    assert (tracks.loc[tracks["rejected_jump"] == 1, "track_valid"] == 0).all()
    assert stats["valid_ball_track_points"] == int((tracks["track_valid"] == 1).sum()) == 6
    assert stats["interpolated_ball_track_points"] == int(tracks["interpolated"].sum())


def test_unfilled_rejected_detection_is_kept_as_flagged_row():
    # Detections at 101, 102 then a far jump at 110 with nothing afterwards:
    # no interpolation can cover frame 110, but the rejection must be recorded.
    dets = pd.concat(
        [
            ball_detections([(100.0, 100.0), (102.0, 100.0)]),
            ball_detections([(700.0, 400.0)], start_frame=110),
        ],
        ignore_index=True,
    )
    tracks = track_ball(dets, FPS, frame_size=FRAME_SIZE)
    row = tracks[tracks["frame_index"] == 110].iloc[0]
    assert row["rejected_jump"] == 1
    assert row["track_valid"] == 0
    assert row["interpolated"] == 0
    assert summarize_ball_tracks(tracks)["rejected_ball_jumps"] == 1


def test_interpolated_points_are_distinguishable_and_never_observed():
    path = densify(STRAIGHT_THROUGH)
    tracks = track_ball(
        ball_detections(path, skip_frames=[105, 106]), FPS, frame_size=FRAME_SIZE
    )
    filled = tracks[tracks["frame_index"].isin([105, 106])]
    assert len(filled) == 2
    assert (filled["interpolated"] == 1).all()
    assert (filled["track_valid"] == 0).all()


def test_impossible_jump_near_rim_makes_outcome_uncertain_with_reason():
    # During the rim passage the frame's detection jumps to another spot next
    # to the rim: the tracker may have confused two objects at the rim.
    path = densify(STRAIGHT_THROUGH)
    jump_frame = _in_zone_frames(path)[1]
    x, y = path[jump_frame - 101]
    dets = ball_detections(path, extra=[(jump_frame, x + 60.0, y)])
    tracks, row = evaluate(dets)

    assert int(tracks["rejected_jump"].sum()) == 1
    assert row["outcome"] == "uncertain", row["make_miss_reason"]
    assert "rejected ball jump" in row["make_miss_reason"]


def test_rejected_detection_far_from_rim_is_only_a_hole_in_the_track():
    # The frame's top detection is far from the rim (e.g. a second ball on the
    # other side of the picture). It says nothing about the rim passage; the
    # frame is a one-frame hole and the made call rests on the observed points.
    path = densify(STRAIGHT_THROUGH)
    jump_frame = _in_zone_frames(path)[1]
    dets = ball_detections(path, extra=[(jump_frame, 760.0, 420.0)])
    tracks, row = evaluate(dets)

    assert int(tracks["rejected_jump"].sum()) == 1
    assert row["outcome"] == "made", row["make_miss_reason"]


def test_interpolation_alone_cannot_establish_a_make():
    # Every scoring-zone frame is unobserved; the tracker bridges the gap with
    # interpolated points only.
    path = densify(STRAIGHT_THROUGH, max_step=20.0)
    zone = _in_zone_frames(path)
    assert 1 <= len(zone) <= 3
    tracks, row = evaluate(ball_detections(path, skip_frames=zone))

    assert (tracks.loc[tracks["frame_index"].isin(zone), "interpolated"] == 1).all()
    assert row["outcome"] == "uncertain", row["make_miss_reason"]
    assert row["used_interpolation_for_outcome"] == 1
    assert "interpolat" in row["make_miss_reason"]
