"""Phase 2b: make/miss geometry fixes found by the pipeline audit.

1. Rim entry for a made call is the first crossing of the rim-top line while
   descending; rising-phase points in the zone are neither entry nor blockers.
2. A rim box's ends are the rim span; the made test shrinks it by a tolerance
   in ball diameters and never widens beyond the rim's ends.
3. A bounded occlusion gap (round(0.13 s * fps) frames) at the rim is allowed
   between an observed descent above the rim and an observed point below it.
4. P0 safety rules still hold.
"""

import math

import numpy as np
import pandas as pd

from outcome_helpers import (
    FPS,
    FRAME_SIZE,
    HOOP_BOX,
    RELEASE_FRAME,
    STRAIGHT_THROUGH,
    ball_detections,
    densify,
    evaluate,
)
from src.analysis.ball_tracker import track_ball

# Derived scoring zone of HOOP_BOX: x 453.8-491.2, y 90.9-130.8.
ZONE_TOP = 90.9
START = RELEASE_FRAME + 1

# A rim box: its left/right ends are the rim's ends.
RIM_BOX = {"x1": 440.0, "y1": 95.0, "x2": 500.0, "y2": 105.0}


# Lowest y still counted as "at the rim" for a derived zone (zone bottom 130.8
# plus half a 16 px ball); frames below it are the net region.
NET_TOP_Y = 138.8


def _fall_path(max_step):
    """STRAIGHT_THROUGH extended so a ball is still observable after the net."""
    return densify(STRAIGHT_THROUGH[:-1] + [(472, 180), (472, 260)], max_step=max_step)


def _gap_in_net(path, n, start=START):
    """Frames of the ``n`` observations right after the ball passes the rim zone.

    A net hides the ball below the rim, so these frames are outside the scoring
    zone: the interpolation gate is not what limits the gap.
    """
    apex = min(range(len(path)), key=lambda i: path[i][1])
    idx = next(i for i in range(apex, len(path)) if path[i][1] > NET_TOP_Y)
    return list(range(start + idx, start + idx + n))


# --- Defect 1: rising path through the zone ---------------------------------

# Camera below rim height: the rising ball overlaps the 2D scoring zone, then
# reaches its apex above the rim and drops straight through it.
RISE_THROUGH_THEN_DROP = [
    (405, 190),
    (450, 135),
    (462, 100),
    (468, 70),
    (472, 52),
    (476, 60),
    (478, 80),
    (478, 100),
    (478, 126),
    (478, 180),
]

# Same rising overlap, then a long air ball that falls well right of the rim.
RISE_THROUGH_THEN_FALL_WIDE = [
    (405, 190),
    (450, 135),
    (462, 100),
    (468, 70),
    (480, 50),
    (500, 58),
    (520, 85),
    (532, 120),
    (540, 180),
]


def test_rising_path_through_zone_does_not_block_descending_entry():
    _, row = evaluate(ball_detections(densify(RISE_THROUGH_THEN_DROP)))
    assert row["outcome"] == "made", row["make_miss_reason"]
    assert row["make_miss_reason"].startswith("made:")
    assert row["evidence_level"] == "clean"
    assert row["max_gap_frames"] == 0


def test_rising_points_in_zone_are_not_entry_when_track_ends_at_apex():
    path = densify(RISE_THROUGH_THEN_DROP[:5])
    _, row = evaluate(ball_detections(path))
    assert row["outcome"] == "uncertain", row["make_miss_reason"]


def test_rising_overlap_then_observed_fall_wide_of_rim_is_missed():
    # Rising-phase zone points neither make the shot nor block the miss rule;
    # the miss rests on the continuously observed fall outside the rim.
    _, row = evaluate(ball_detections(densify(RISE_THROUGH_THEN_FALL_WIDE)))
    assert row["outcome"] == "missed", row["make_miss_reason"]
    assert row["make_miss_reason"].startswith("missed:")


# --- Defect 2: rim span in ball diameters ------------------------------------


def test_default_hoop_box_derivation_is_unchanged():
    from src.vision.hoop_zones import derive_rim_scoring_zone

    z = derive_rim_scoring_zone(HOOP_BOX)
    assert (round(z["x1"], 1), round(z["y1"], 1), round(z["x2"], 1), round(z["y2"], 1)) == (
        453.8,
        90.9,
        491.2,
        130.8,
    )


def test_rim_box_ends_are_the_rim_span():
    from src.vision.hoop_zones import resolve_rim_scoring_zone

    z = resolve_rim_scoring_zone(RIM_BOX, hoop_box_kind="rim")
    assert (z["x1"], z["y1"], z["x2"], z["y2"]) == (440.0, 95.0, 500.0, 105.0)


def test_scoring_span_shrinks_by_ball_diameters_and_never_widens():
    from src.vision.hoop_zones import (
        EXPECTED_BALL_TO_RIM_RATIO,
        SCORING_SPAN_SHRINK_BALL_DIAMETERS,
        resolve_rim_scoring_zone,
        scoring_span,
    )

    zone = resolve_rim_scoring_zone(RIM_BOX, hoop_box_kind="rim")
    span = scoring_span(zone, 16.0)
    shrink = SCORING_SPAN_SHRINK_BALL_DIAMETERS * 16.0
    assert span["made_x1"] == 440.0 + shrink and span["made_x2"] == 500.0 - shrink
    assert (span["exit_x1"], span["exit_x2"]) == (440.0, 500.0)
    assert span["ball_diameter_source"] == "observed_detections"

    fallback = scoring_span(zone, None)
    assert math.isclose(fallback["ball_diameter_px"], 60.0 * EXPECTED_BALL_TO_RIM_RATIO)
    assert fallback["ball_diameter_source"] == "expected_rim_ratio"

    implausible = scoring_span(zone, 2.0)  # 3% of the rim width
    assert implausible["ball_diameter_source"] == "expected_rim_ratio"

    for d in (None, 5.0, 16.0, 31.2, 60.0, 200.0):
        s = scoring_span(zone, d)
        assert 440.0 <= s["made_x1"] < s["made_x2"] <= 500.0
        assert 440.0 <= s["exit_x1"] and s["exit_x2"] <= 500.0


def test_legacy_span_mode_is_reachable():
    from src.vision.hoop_zones import (
        RIM_ZONE_TOLERANCE_PX,
        SPAN_MODE_LEGACY_PX,
        resolve_rim_scoring_zone,
        scoring_span,
    )

    zone = resolve_rim_scoring_zone(RIM_BOX, hoop_box_kind="rim")
    s = scoring_span(zone, 16.0, mode=SPAN_MODE_LEGACY_PX)
    assert s["made_x1"] == 440.0 - RIM_ZONE_TOLERANCE_PX
    assert s["made_x2"] == 500.0 + RIM_ZONE_TOLERANCE_PX


def _rim_box_descent(x):
    return densify([(405, 190), (430, 60), (460, 40), (x - 10, 45), (x, 70), (x, 100), (x, 180)])


def test_descent_through_outer_part_of_rim_box_is_made():
    # x = 494 lies outside the old central 44% (456.8-483.2, +/-10 px) of this
    # box but inside the rim's ends shrunk by a quarter ball diameter (444-496).
    _, row = evaluate(
        ball_detections(_rim_box_descent(494)), hoop_box=RIM_BOX, hoop_box_kind="rim"
    )
    assert row["outcome"] == "made", row["make_miss_reason"]
    assert row["scoring_span_x1"] == 444.0 and row["scoring_span_x2"] == 496.0
    assert row["ball_diameter_px"] == 16.0


def test_descent_at_rim_edge_is_uncertain_and_beyond_rim_end_is_missed():
    # Inside the rim's end but outside the made span: could be either.
    _, row = evaluate(
        ball_detections(_rim_box_descent(498)), hoop_box=RIM_BOX, hoop_box_kind="rim"
    )
    assert row["outcome"] == "uncertain", row["make_miss_reason"]
    assert row["make_miss_reason"].startswith("uncertain:")
    # Ball centre beyond the rim's end while falling past it: cannot be in.
    _, row = evaluate(
        ball_detections(_rim_box_descent(503)), hoop_box=RIM_BOX, hoop_box_kind="rim"
    )
    assert row["outcome"] == "missed", row["make_miss_reason"]


def test_legacy_span_mode_reproduces_old_permissive_bounds_for_comparison():
    dets = ball_detections(_rim_box_descent(498))
    _, legacy = evaluate(
        dets, hoop_box=RIM_BOX, hoop_box_kind="rim", scoring_span_mode="legacy_zone_px_tolerance"
    )
    assert legacy["outcome"] == "made", legacy["make_miss_reason"]


# --- Defect 3: bounded occlusion gap at the rim ------------------------------


def test_short_occlusion_below_rim_is_occluded_make_not_interpolation_evidence():
    # 3 hidden frames in the net: the tracker fills them with interpolated
    # points, which are not evidence; the call rests on the observed points
    # above and below the gap.
    path = _fall_path(12.0)
    tracks, row = evaluate(ball_detections(path, skip_frames=_gap_in_net(path, 3)))
    assert int(tracks["interpolated"].sum()) == 3
    assert row["outcome"] == "made", row["make_miss_reason"]
    assert row["evidence_level"] == "occluded"
    assert row["max_gap_frames"] == 3
    assert row["used_interpolation_for_outcome"] == 0
    assert "unobserved for 3 frame(s)" in row["make_miss_reason"]


def test_occlusion_gap_limit_scales_with_fps():
    # Limit = round(0.13 s * fps): 4 frames at 30 fps, 8 frames at 60 fps.
    path30 = _fall_path(12.0)
    _, ok30 = evaluate(ball_detections(path30, skip_frames=_gap_in_net(path30, 4)))
    assert ok30["outcome"] == "made", ok30["make_miss_reason"]
    assert ok30["evidence_level"] == "occluded" and ok30["max_gap_frames"] == 4

    _, long30 = evaluate(ball_detections(path30, skip_frames=_gap_in_net(path30, 5)))
    assert long30["outcome"] == "uncertain", long30["make_miss_reason"]
    assert "unobserved gap during rim passage" in long30["make_miss_reason"]

    path60 = _fall_path(6.0)
    _, ok60 = evaluate(
        ball_detections(path60, skip_frames=_gap_in_net(path60, 8), fps=60.0), fps=60.0
    )
    assert ok60["outcome"] == "made", ok60["make_miss_reason"]
    assert ok60["max_gap_frames"] == 8

    _, long60 = evaluate(
        ball_detections(path60, skip_frames=_gap_in_net(path60, 9), fps=60.0), fps=60.0
    )
    assert long60["outcome"] == "uncertain", long60["make_miss_reason"]
    assert "unobserved gap during rim passage" in long60["make_miss_reason"]


def test_clean_passage_has_no_gap_and_clean_evidence_level():
    path = _fall_path(12.0)
    _, row = evaluate(ball_detections(path))
    assert row["outcome"] == "made", row["make_miss_reason"]
    assert row["evidence_level"] == "clean" and row["max_gap_frames"] == 0


def test_bridged_gap_with_reappearance_outside_rim_is_not_made():
    before = densify([(405, 190), (430, 90), (446, 60), (462, 58), (470, 74), (471, 84)])
    after = [(446, 140), (440, 152), (434, 164), (428, 176)]
    dets = pd.concat(
        [ball_detections(before), ball_detections(after, start_frame=START + len(before) + 3)],
        ignore_index=True,
    )
    _, row = evaluate(dets)
    assert row["outcome"] == "uncertain", row["make_miss_reason"]
    assert "outside rim bounds" in row["make_miss_reason"]


def test_bridged_gap_without_observed_descent_before_it_is_not_made():
    # The ball descends into the rim, stalls there (no downward motion), is
    # hidden for 3 frames, then is seen below the rim inside the span. Nothing
    # shows it descending right before the gap.
    before = densify(
        [(405, 190), (430, 90), (446, 60), (462, 58), (470, 74), (472, 83), (472, 92), (472, 100)]
    )
    before += [(472.0, 100.0)] * 3
    after = [(472, 141), (472, 152), (472, 165)]
    dets = pd.concat(
        [ball_detections(before), ball_detections(after, start_frame=START + len(before) + 3)],
        ignore_index=True,
    )
    _, row = evaluate(dets)
    assert row["outcome"] == "uncertain", row["make_miss_reason"]
    assert "not observed descending before the unobserved gap" in row["make_miss_reason"]


def test_gap_hiding_most_of_the_rim_zone_stays_on_the_interpolation_gate():
    # The same 3 hidden frames placed over the scoring zone: the interpolation
    # ratio gate still withholds the call.
    path = _fall_path(12.0)
    apex = min(range(len(path)), key=lambda i: path[i][1])
    idx = next(i for i in range(apex, len(path)) if path[i][1] > 100)
    zone_gap = list(range(START + idx, START + idx + 3))
    _, row = evaluate(ball_detections(path, skip_frames=zone_gap))
    assert row["outcome"] == "uncertain", row["make_miss_reason"]
    assert row["used_interpolation_for_outcome"] == 1
    assert "interpolat" in row["make_miss_reason"]


def test_interpolated_rows_below_rim_never_constitute_evidence():
    path = densify(STRAIGHT_THROUGH)
    dets = ball_detections(path)
    tracks = track_ball(dets, FPS, frame_size=FRAME_SIZE)
    last_above = START + max(i for i in range(len(path) - 1) if path[i][1] < ZONE_TOP <= path[i + 1][1])
    after = tracks["frame_index"] > last_above
    tracks.loc[after, "interpolated"] = 1
    tracks.loc[after, "track_valid"] = 0
    _, row = evaluate(dets, tracks=tracks)
    assert row["outcome"] == "uncertain", row["make_miss_reason"]
    assert row["used_interpolation_for_outcome"] == 1


# --- Contract and P0 guards --------------------------------------------------


def test_outcome_rows_carry_additive_evidence_columns(tmp_path):
    from src.analysis.make_miss_detector import OUTCOME_CSV_COLUMNS, save_shot_outcomes

    for col in ("evidence_level", "max_gap_frames", "ball_diameter_px", "scoring_span_x1", "scoring_span_x2"):
        assert col in OUTCOME_CSV_COLUMNS
    _, row = evaluate(ball_detections(densify(STRAIGHT_THROUGH)))
    assert row["outcome"] == "made"
    assert row["evidence_level"] == "clean" and row["max_gap_frames"] == 0

    out = save_shot_outcomes(pd.DataFrame([row.to_dict()]), tmp_path / "shot_outcomes.csv")
    saved = pd.read_csv(out)
    assert saved.loc[0, "evidence_level"] == "clean"
    assert saved.loc[0, "max_gap_frames"] == 0


def test_no_hoop_stays_uncertain_and_gap_is_not_reported_as_zero():
    from src.analysis.make_miss_detector import detect_shot_outcomes

    dets = ball_detections(densify(STRAIGHT_THROUGH))
    tracks = track_ball(dets, FPS, frame_size=FRAME_SIZE)
    shots = pd.DataFrame(
        [{"shot_id": 1, "start_frame": 95, "peak_frame": RELEASE_FRAME, "end_frame": 112, "shooting_side": "right"}]
    )
    for kwargs in (
        {"hoop_detection_method": "none"},
        {"hoop_detection_method": "auto_rim_fallback", "hoop_unavailable_reason": "rejected estimate"},
    ):
        row = detect_shot_outcomes(
            shots, tracks, dets, FPS, ball_detection_method="orange_hsv_fallback", **kwargs
        ).iloc[0]
        assert row["outcome"] == "uncertain", row["make_miss_reason"]
        assert pd.isna(row.get("max_gap_frames", np.nan))


def test_manual_rim_zone_straight_through_is_still_made():
    _, row = evaluate(
        ball_detections(densify(STRAIGHT_THROUGH)),
        manual_rim_zone={"x1": 450.0, "y1": 92.0, "x2": 495.0, "y2": 132.0},
    )
    assert row["outcome"] == "made", row["make_miss_reason"]
