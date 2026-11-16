"""P0-c: a made basket needs observed entry from above and exit below the rim
inside the rim's horizontal bounds; missing evidence is never a miss."""

import pandas as pd

from outcome_helpers import (
    CLEAR_MISS,
    FPS,
    FRAME_SIZE,
    SIDEWAYS_EXIT,
    STRAIGHT_THROUGH,
    ball_detections,
    densify,
    evaluate,
)


def test_straight_through_is_made():
    _, row = evaluate(ball_detections(densify(STRAIGHT_THROUGH)))
    assert row["outcome"] == "made", row["make_miss_reason"]
    assert row["make_miss_reason"].startswith("made:")


def test_sideways_exit_is_not_made():
    _, row = evaluate(ball_detections(densify(SIDEWAYS_EXIT)))
    assert row["outcome"] == "uncertain", row["make_miss_reason"]
    assert "outside rim bounds" in row["make_miss_reason"]


def test_zone_entry_without_observed_entry_from_above_is_not_made():
    # Ball first appears already at rim height beside the zone, slides in
    # sideways and drops. No observation above the rim => no made call.
    path = densify([(405, 190), (436, 122), (452, 112), (470, 112), (472, 126), (472, 180)])
    _, row = evaluate(ball_detections(path))
    assert row["outcome"] == "uncertain", row["make_miss_reason"]
    assert "entry from above" in row["make_miss_reason"]


def test_track_ending_at_rim_is_uncertain_not_missed():
    # Ball approaches the hoop and the track simply ends (occlusion / lost
    # detection). Missing evidence must not become a miss.
    path = densify([(405, 190), (428, 108), (434, 96), (438, 100)])
    _, row = evaluate(ball_detections(path))
    assert row["outcome"] == "uncertain", row["make_miss_reason"]
    assert row["make_miss_reason"].startswith("uncertain:")


def test_unobserved_gap_across_rim_height_is_uncertain_not_missed():
    # Ball is seen above the rim beside the zone, then nothing for 8 frames,
    # then far below. It could have passed through the zone unobserved.
    path = densify(CLEAR_MISS)
    at_height = next(i for i, (_, y) in enumerate(path) if y <= 100)
    skip = range(101 + at_height + 4, 101 + at_height + 12)
    _, row = evaluate(ball_detections(path, skip_frames=skip))
    assert row["outcome"] == "uncertain", row["make_miss_reason"]


def test_continuously_observed_fall_outside_zone_is_missed():
    _, row = evaluate(ball_detections(densify(CLEAR_MISS)))
    assert row["outcome"] == "missed", row["make_miss_reason"]
    assert row["make_miss_reason"].startswith("missed:")


def test_high_arc_then_side_entry_at_rim_height_is_not_made():
    # The ball is seen above the rim early, but then comes down beside the
    # zone and slides in sideways at rim height. An earlier high point is not
    # an entry from above.
    path = densify(
        [(405, 190), (410, 60), (425, 70), (430, 112), (452, 112), (470, 114), (472, 126), (472, 180)]
    )
    _, row = evaluate(ball_detections(path))
    assert row["outcome"] == "uncertain", row["make_miss_reason"]
    assert "entry from above" in row["make_miss_reason"]


def test_high_arc_then_entry_from_below_is_not_made():
    # High arc, ball drops below the rim outside the zone, rises into the zone
    # from underneath and falls again.
    path = densify(
        [(405, 190), (410, 60), (425, 70), (432, 160), (452, 150), (468, 124), (470, 112), (472, 126), (472, 180)]
    )
    _, row = evaluate(ball_detections(path))
    assert row["outcome"] != "made", row["make_miss_reason"]
    assert row["make_miss_reason"].startswith("uncertain:")


def test_unobserved_hole_during_rim_passage_is_not_made():
    # Entry from above is observed, then nothing for 8 frames, then the ball
    # is below the rim inside the bounds.
    path = densify(STRAIGHT_THROUGH)
    in_zone = [101 + i for i, (x, y) in enumerate(path) if 84 <= y <= 130 and x >= 444]
    skip = range(in_zone[2], in_zone[2] + 8)
    _, row = evaluate(ball_detections(path, skip_frames=skip))
    assert row["outcome"] == "uncertain", row["make_miss_reason"]


def test_straight_through_is_made_for_taller_scoring_zone_at_any_phase():
    # Zones taller than 40 px have a band between the zone's tolerance edge and
    # the below-rim line; a point landing there must not block a made call.
    from src.analysis.ball_tracker import track_ball
    from src.analysis.make_miss_detector import detect_shot_outcomes

    hoop = {"x1": 420.0, "y1": 60.0, "x2": 545.0, "y2": 220.0}
    # Derived zone: x 455-510, y 95.2-162.4; below line 179.2.
    shots = pd.DataFrame(
        [{"shot_id": 1, "start_frame": 95, "peak_frame": 100, "end_frame": 112, "shooting_side": "right"}]
    )
    pose = pd.DataFrame([{"frame_index": 100, "right_wrist_x": 380.0, "right_wrist_y": 230.0}])
    for phase in range(12):
        path = densify(
            [(385, 220), (430, 80), (455, 50), (478, 48), (482, 60 + phase), (482, 260)],
            max_step=11.0,
        )
        dets = ball_detections(path)
        tracks = track_ball(dets, FPS, frame_size=FRAME_SIZE)
        row = detect_shot_outcomes(
            shots, tracks, dets, FPS, manual_hoop_box=hoop,
            hoop_detection_method="manual_config",
            ball_detection_method="orange_hsv_fallback", pose_df=pose,
        ).iloc[0]
        assert row["outcome"] == "made", (phase, row["make_miss_reason"])
