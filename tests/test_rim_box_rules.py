"""Made/missed rules when the confirmed box is the rim itself (hoop_box_kind="rim").

The call follows the ball's final descent past the rim: touches, bounces and
rolls on the rim before it are allowed, because most misses touch the rim.
"""

from __future__ import annotations

import pandas as pd

from outcome_helpers import RELEASE_FRAME, ball_detections, densify, evaluate

START = RELEASE_FRAME + 1
# Made span with a 16 px ball: 444-496. Below-rim line: 105 + 8 = 113.
RIM_BOX = {"x1": 440.0, "y1": 95.0, "x2": 500.0, "y2": 105.0}


def _rim(dets, **kw):
    return evaluate(dets, hoop_box=RIM_BOX, hoop_box_kind="rim", **kw)


def test_bounce_off_back_rim_falling_outside_is_missed():
    path = densify([(405, 190), (430, 60), (460, 40), (492, 90), (510, 72), (530, 90), (540, 140), (545, 200)])
    _, row = _rim(ball_detections(path))
    assert row["outcome"] == "missed", row["make_miss_reason"]
    assert "outside the rim's ends" in row["make_miss_reason"]


def test_roll_on_rim_edge_then_drop_through_is_made():
    # First touches the left edge (crossing the rim top outside the made
    # span), pops up, then drops straight through the middle.
    path = densify(
        [(405, 190), (425, 60), (438, 50), (441, 96), (452, 78), (462, 76), (468, 96), (470, 120), (470, 180)]
    )
    _, row = _rim(ball_detections(path))
    assert row["outcome"] == "made", row["make_miss_reason"]


def test_entry_from_above_then_rolling_out_past_rim_end_is_missed():
    path = densify(
        [(405, 190), (440, 50), (470, 50), (470, 98), (452, 101), (436, 104), (430, 130), (428, 180)]
    )
    _, row = _rim(ball_detections(path))
    assert row["outcome"] == "missed", row["make_miss_reason"]


def test_drop_at_rim_edge_inside_rim_end_stays_uncertain():
    path = densify([(405, 190), (440, 50), (470, 40), (497, 70), (498, 100), (498, 180)])
    _, row = _rim(ball_detections(path))
    assert row["outcome"] == "uncertain", row["make_miss_reason"]


def test_ball_slowing_in_net_before_a_short_hole_is_made_at_60fps():
    # At 60 fps the ball slows in the net to about 1 px per frame, and with
    # detection jitter the last step before a 3-frame hole is only 0.5 px:
    # descending over two frames, not over the last one.
    fps = 60.0
    before = densify([(405, 190), (440, 50), (470, 40), (470, 100)], max_step=6.0)
    before += [(470.0, y) for y in (100.5, 102.2, 102.7, 104.4, 104.9)]
    after = [(470.0, 118.0 + 6.0 * k) for k in range(10)]
    dets = pd.concat(
        [
            ball_detections(before, fps=fps),
            ball_detections(after, start_frame=START + len(before) + 3, fps=fps),
        ],
        ignore_index=True,
    )
    _, row = _rim(dets, fps=fps, end_frame=140)
    assert row["outcome"] == "made", row["make_miss_reason"]


def test_hoop_box_kind_keeps_previous_behaviour_for_a_rim_bounce():
    path = densify([(405, 190), (430, 60), (460, 40), (492, 90), (510, 72), (530, 90), (540, 140), (545, 200)])
    _, rim_row = _rim(ball_detections(path))
    _, hoop_row = evaluate(ball_detections(path), hoop_box=RIM_BOX)
    assert rim_row["outcome"] == "missed"
    assert hoop_row["scoring_span_x1"] != rim_row["scoring_span_x1"]
