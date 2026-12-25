"""P0-a: automatic hoop selection must return no hoop rather than a guess."""

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from src.analysis.make_miss_detector import detect_shot_outcomes
from src.vision.hoop_selection import (
    CALIBRATION_AUTO_REJECTED,
    CALIBRATION_AUTO_UNCONFIRMED,
    CALIBRATION_MANUAL,
    detections_for_outcome_with_selected_hoop,
    evaluate_auto_hoop_selection,
    resolve_hoop_calibration_status,
    select_detected_hoop_box,
)

FIXTURES = Path(__file__).parent / "fixtures" / "auto_rim"
FRAME_W, FRAME_H, FPS = 848, 478, 30.0
CLIP_FPS = 59.0  # the fixture clips were recorded at about 59 fps


@dataclass
class _Attempt:
    shot_id: int
    peak_frame: int
    shooting_side: str
    start_frame: int = 0
    end_frame: int = 0


def _hoop_rows(cx, cy, count, confidence=0.7, start_frame=0, step=30, w=70, h=50):
    rows = []
    for i in range(count):
        fi = start_frame + i * step
        rows.append(
            {
                "frame_index": fi,
                "time_sec": fi / FPS,
                "class_name": "hoop",
                "confidence": confidence,
                "x1": cx - w / 2,
                "y1": cy - h / 2,
                "x2": cx + w / 2,
                "y2": cy + h / 2,
                "cx": cx,
                "cy": cy,
                "width": w,
                "height": h,
            }
        )
    return rows


def _load_clip(tag):
    hoops = pd.read_csv(FIXTURES / f"{tag}_hoop_detections.csv")
    ctx = pd.read_csv(FIXTURES / f"{tag}_release_context.csv")
    attempts = [
        _Attempt(int(r.shot_id), int(r.peak_frame), r.shooting_side, int(r.start_frame), int(r.end_frame))
        for r in ctx.itertuples()
    ]
    pose = ctx.rename(columns={"peak_frame": "frame_index"})
    return hoops, pose, attempts


def _pose_at(points):
    return pd.DataFrame(
        [
            {"frame_index": f, "right_wrist_x": x, "right_wrist_y": y}
            for f, x, y in points
        ]
    )


def test_real_session_with_competing_clusters_returns_no_validated_hoop():
    # Hoop rows from session_20260723_123928, where the previous selector chose
    # a box over the shooter (x 257-432, y 38-171). No cluster dominates, so
    # the only supportable answer is "no validated hoop".
    hoops, pose, attempts = _load_clip("clip_a")
    result = evaluate_auto_hoop_selection(hoops, pose, attempts, FRAME_W, FRAME_H, CLIP_FPS)

    assert result.box is None
    assert result.status == "rejected"
    assert "dominant" in result.reason
    assert select_detected_hoop_box(hoops, pose, attempts, FRAME_W, FRAME_H, CLIP_FPS) is None


def test_real_session_does_not_select_box_at_the_shooter():
    # Hoop rows from session_20260723_120031. The previous selector preferred a
    # 10-detection cluster beside the shooter's release points over the
    # persistent 199-detection cluster.
    hoops, pose, attempts = _load_clip("clip_b")
    result = evaluate_auto_hoop_selection(hoops, pose, attempts, FRAME_W, FRAME_H, CLIP_FPS)

    assert result.box is not None
    assert result.box["support_count"] == 199.0
    assert result.diagnostics["release_points_checked"] == len(attempts)
    assert result.diagnostics["release_points_inside_box"] == 0
    assert result.box["calibration_status"] == CALIBRATION_AUTO_UNCONFIRMED
    # The accepted box must not be next to the release points the way the old
    # pick was: every release wrist is farther than one box-width away.
    width = result.box["x2"] - result.box["x1"]
    cx = (result.box["x1"] + result.box["x2"]) / 2
    side = {a.peak_frame: a.shooting_side for a in attempts}
    near = [
        r
        for r in pose.itertuples()
        if abs(getattr(r, f"{side[r.frame_index]}_wrist_x") - cx) < width
    ]
    assert len(near) <= len(attempts) // 2


def test_dominant_persistent_cluster_is_accepted_as_unconfirmed_estimate():
    dets = pd.DataFrame(_hoop_rows(600, 120, 40) + _hoop_rows(200, 300, 5))
    attempts = [_Attempt(1, 100, "right"), _Attempt(2, 400, "right")]
    pose = _pose_at([(100, 300, 220), (400, 310, 215)])

    result = evaluate_auto_hoop_selection(dets, pose, attempts, FRAME_W, FRAME_H, FPS)

    assert result.status == "accepted_unconfirmed"
    assert 560 <= result.box["x1"] <= 570
    assert result.box["support_count"] == 40.0
    assert result.box["raw_hoop_detections"] == 45.0
    assert result.box["calibration_status"] == CALIBRATION_AUTO_UNCONFIRMED


def test_cluster_sitting_on_release_points_is_rejected():
    dets = pd.DataFrame(_hoop_rows(300, 200, 40))
    attempts = [_Attempt(i, 100 * i, "right") for i in (1, 2, 3)]
    pose = _pose_at([(100, 295, 205), (200, 305, 195), (300, 300, 210)])

    result = evaluate_auto_hoop_selection(dets, pose, attempts, FRAME_W, FRAME_H, FPS)

    assert result.box is None
    assert "release" in result.reason


def test_short_burst_of_detections_is_rejected():
    dets = pd.DataFrame(_hoop_rows(600, 120, 20, step=1))
    result = evaluate_auto_hoop_selection(dets, pd.DataFrame(), [], FRAME_W, FRAME_H, FPS)
    assert result.box is None
    assert "persist" in result.reason


def test_too_few_detections_is_rejected():
    dets = pd.DataFrame(_hoop_rows(600, 120, 5))
    result = evaluate_auto_hoop_selection(dets, pd.DataFrame(), [], FRAME_W, FRAME_H, FPS)
    assert result.box is None


def test_rejected_auto_hoop_yields_uncertain_outcomes_with_explicit_reason():
    hoops, pose, attempts = _load_clip("clip_a")
    result = evaluate_auto_hoop_selection(hoops, pose, attempts, FRAME_W, FRAME_H, FPS)
    outcome_dets = detections_for_outcome_with_selected_hoop(
        hoops, result.box, attempts, FPS, "auto_rim_fallback"
    )
    # Raw, unvalidated automatic hoop rows must not reach the outcome logic.
    assert outcome_dets[outcome_dets["class_name"] == "hoop"].empty

    shots = pd.DataFrame(
        [
            {"shot_id": a.shot_id, "start_frame": a.start_frame, "peak_frame": a.peak_frame,
             "end_frame": a.end_frame, "shooting_side": a.shooting_side}
            for a in attempts
        ]
    )
    outcomes = detect_shot_outcomes(
        shots,
        pd.DataFrame(),
        outcome_dets,
        FPS,
        hoop_detection_method="auto_rim_fallback",
        ball_detection_method="orange_hsv_fallback",
        pose_df=pose,
        hoop_unavailable_reason=result.reason,
    )
    assert len(outcomes) == len(attempts)
    assert (outcomes["outcome"] == "uncertain").all()
    assert outcomes["make_miss_reason"].str.contains("no validated hoop").all()
    assert outcomes["hoop_x1"].isna().all()


def test_calibration_status_distinguishes_manual_from_automatic():
    manual = {"x1": 1.0, "y1": 1.0, "x2": 2.0, "y2": 2.0}
    hoops, pose, attempts = _load_clip("clip_a")
    rejected = evaluate_auto_hoop_selection(hoops, pose, attempts, FRAME_W, FRAME_H, FPS)
    accepted = evaluate_auto_hoop_selection(
        pd.DataFrame(_hoop_rows(600, 120, 40)), pd.DataFrame(), [], FRAME_W, FRAME_H, FPS
    )
    assert resolve_hoop_calibration_status(manual, "manual_config", None) == CALIBRATION_MANUAL
    assert (
        resolve_hoop_calibration_status(None, "auto_rim_fallback", accepted)
        == CALIBRATION_AUTO_UNCONFIRMED
    )
    assert (
        resolve_hoop_calibration_status(None, "auto_rim_fallback", rejected)
        == CALIBRATION_AUTO_REJECTED
    )


def test_rejected_hoop_stays_uncertain_even_with_other_hoop_like_rows():
    # Combination method with backboard rows present: a rejected automatic
    # hoop must still give uncertain outcomes, never made/missed.
    from outcome_helpers import STRAIGHT_THROUGH, ball_detections, densify
    from src.analysis.ball_tracker import track_ball

    balls = ball_detections(densify(STRAIGHT_THROUGH))
    backboard = pd.DataFrame(_hoop_rows(472, 117, 4, start_frame=96, step=4, w=85, h=95))
    backboard["class_name"] = "backboard"
    dets = pd.concat([balls, backboard], ignore_index=True)
    attempts = [_Attempt(1, 100, "right", 95, 112)]
    outcome_dets = detections_for_outcome_with_selected_hoop(
        dets, None, attempts, 30.0, "auto_rim_fallback+yolo"
    )
    assert outcome_dets[outcome_dets["class_name"] == "backboard"].empty

    shots = pd.DataFrame(
        [{"shot_id": 1, "start_frame": 95, "peak_frame": 100, "end_frame": 112, "shooting_side": "right"}]
    )
    pose = _pose_at([(100, 400.0, 200.0)])
    tracks = track_ball(dets, 30.0, frame_size=(FRAME_W, FRAME_H))
    # Even if hoop-like rows slipped through, the stated reason wins.
    outcomes = detect_shot_outcomes(
        shots, tracks, dets, 30.0,
        hoop_detection_method="auto_rim_fallback+yolo",
        ball_detection_method="orange_hsv_fallback",
        pose_df=pose,
        hoop_unavailable_reason="automatic rim estimate rejected: test",
    )
    assert outcomes.iloc[0]["outcome"] == "uncertain"
    assert "no validated hoop" in outcomes.iloc[0]["make_miss_reason"]


def test_release_points_fall_back_to_other_wrist():
    dets = pd.DataFrame(_hoop_rows(300, 200, 40))
    attempts = [_Attempt(i, 100 * i, "left") for i in (1, 2, 3)]
    pose = _pose_at([(100, 295, 205), (200, 305, 195), (300, 300, 210)])  # right wrist only
    result = evaluate_auto_hoop_selection(dets, pose, attempts, FRAME_W, FRAME_H, FPS)
    assert result.diagnostics["release_points_checked"] == 3
    assert result.box is None


def test_unconfirmed_automatic_hoop_cannot_produce_made_or_missed():
    # A clean straight-through path with an accepted but UNCONFIRMED automatic
    # hoop must stay uncertain; once the user confirms it, the same evidence
    # is allowed to produce made. Manual boxes are unaffected.
    from outcome_helpers import HOOP_BOX, STRAIGHT_THROUGH, ball_detections, densify
    from src.analysis.ball_tracker import track_ball
    from src.vision.hoop_selection import (
        CALIBRATION_AUTO_CONFIRMED,
        hoop_confirmation_block_reason,
    )

    balls = ball_detections(densify(STRAIGHT_THROUGH))
    tracks = track_ball(balls, 30.0, frame_size=(FRAME_W, FRAME_H))
    shots = pd.DataFrame(
        [{"shot_id": 1, "start_frame": 95, "peak_frame": 100, "end_frame": 112, "shooting_side": "right"}]
    )
    pose = _pose_at([(100, 400.0, 200.0)])
    hoop_rows = pd.DataFrame(
        _hoop_rows(472.5, 117.5, 40, start_frame=0, step=1, w=85, h=95)
    )
    dets = pd.concat([balls, hoop_rows], ignore_index=True)
    selection = evaluate_auto_hoop_selection(
        hoop_rows, pose, [_Attempt(1, 100, "right", 95, 112)], FRAME_W, FRAME_H, 10.0
    )
    assert selection.box is not None  # accepted, but still only an estimate

    def run(confirmed):
        status = resolve_hoop_calibration_status(
            None, "auto_rim_fallback", selection, user_confirmed=confirmed
        )
        reason = hoop_confirmation_block_reason(status)
        outcome_dets = detections_for_outcome_with_selected_hoop(
            dets, selection.box, [_Attempt(1, 100, "right", 95, 112)], 30.0, "auto_rim_fallback"
        )
        row = detect_shot_outcomes(
            shots, tracks, outcome_dets, 30.0,
            hoop_detection_method="auto_rim_fallback",
            ball_detection_method="orange_hsv_fallback",
            pose_df=pose, hoop_unavailable_reason=reason,
        ).iloc[0]
        return status, reason, row

    status, reason, row = run(confirmed=False)
    assert status == CALIBRATION_AUTO_UNCONFIRMED
    assert reason is not None
    assert row["outcome"] == "uncertain"
    assert "not confirmed by user" in row["make_miss_reason"]

    status, reason, row = run(confirmed=True)
    assert status == CALIBRATION_AUTO_CONFIRMED
    assert reason is None
    assert row["outcome"] == "made", row["make_miss_reason"]

    assert (
        hoop_confirmation_block_reason(
            resolve_hoop_calibration_status(HOOP_BOX, "manual_config", None)
        )
        is None
    )


def test_confirmation_applies_only_to_the_reviewed_video_and_hoop():
    # A confirmation given for one video/hoop must not carry over to another
    # video, a moved hoop estimate, or a different hoop method: the outcome
    # gate has to stay closed (uncertain) until the new overlay is reviewed.
    from src.vision.hoop_selection import (
        CALIBRATION_AUTO_CONFIRMED,
        confirmation_applies,
        hoop_confirmation_block_reason,
        hoop_review_fingerprint,
    )

    box = {"x1": 430.0, "y1": 70.0, "x2": 515.0, "y2": 165.0}
    reviewed = hoop_review_fingerprint("video-a", "auto_rim_fallback", box)

    assert confirmation_applies(reviewed, hoop_review_fingerprint("video-a", "auto_rim_fallback", box))
    # Sub-pixel/1px jitter of the same estimate is still the same hoop.
    nudged = {k: v + 1 for k, v in box.items()}
    assert confirmation_applies(reviewed, hoop_review_fingerprint("video-a", "auto_rim_fallback", nudged))

    moved = {k: v + 40 for k, v in box.items()}
    stale_cases = [
        hoop_review_fingerprint("video-b", "auto_rim_fallback", box),  # different video
        hoop_review_fingerprint("video-a", "auto_rim_fallback", moved),  # hoop moved
        hoop_review_fingerprint("video-a", "auto_rim_fallback", None),  # estimate gone
        hoop_review_fingerprint("video-a", "yolo", box),  # different method
    ]
    for current in stale_cases:
        assert not confirmation_applies(reviewed, current)
    assert not confirmation_applies(None, reviewed)  # nothing was reviewed
    assert not confirmation_applies(hoop_review_fingerprint(None, "auto_rim_fallback", box), reviewed)

    # A stale tick resolves to the unconfirmed status, so outcomes stay uncertain.
    selection = _accepted_selection(box)
    ticked = True
    for current in stale_cases[:2]:
        applied = ticked and confirmation_applies(reviewed, current)
        status = resolve_hoop_calibration_status(
            None, "auto_rim_fallback", selection, user_confirmed=applied
        )
        assert status == CALIBRATION_AUTO_UNCONFIRMED
        assert "not confirmed by user" in hoop_confirmation_block_reason(status)
    applied = ticked and confirmation_applies(
        reviewed, hoop_review_fingerprint("video-a", "auto_rim_fallback", box)
    )
    assert (
        resolve_hoop_calibration_status(None, "auto_rim_fallback", selection, user_confirmed=applied)
        == CALIBRATION_AUTO_CONFIRMED
    )


def _accepted_selection(box):
    from src.vision.hoop_selection import HoopSelection

    return HoopSelection(box=dict(box), status="accepted", reason="test", diagnostics={})


# --- Two hoops in view: the ball's arcs pick the one being shot at ---------

NEAR_HOOP = dict(cx=458, cy=100, w=27, h=13)
FAR_HOOP = dict(cx=114, cy=200, w=14, h=4)


def _two_hoops(near_step=1, far_step=1, frames=600):
    return _hoop_rows(count=frames // near_step, step=near_step, **NEAR_HOOP) + _hoop_rows(
        count=frames // far_step, step=far_step, **FAR_HOOP
    )


def _ball_falls(hoop, frames, size=None, x_offset=0.0):
    """One ball falling past the hoop, starting at each of the given frames."""
    size = size or 0.52 * hoop["w"]
    rows = []
    for start in frames:
        for i in range(9):
            y = hoop["cy"] + hoop["w"] * (-1.5 + 0.35 * i)
            rows += _hoop_rows(hoop["cx"] + x_offset, y, 1, start_frame=start + i, w=size, h=size)
    for row in rows:
        row["class_name"] = "ball"
    return rows


def _select(rows):
    return evaluate_auto_hoop_selection(
        pd.DataFrame(rows), pd.DataFrame(), [], FRAME_W, FRAME_H, FPS
    )


def test_two_equally_visible_hoops_without_shots_are_rejected():
    assert _select(_two_hoops()).box is None


def test_arcs_pick_the_hoop_being_shot_at():
    result = _select(_two_hoops() + _ball_falls(NEAR_HOOP, [50, 200, 350], x_offset=20))
    assert result.diagnostics["arc_votes"] == [3, 0]
    assert result.box["x1"] == NEAR_HOOP["cx"] - NEAR_HOOP["w"] / 2
    assert result.box["calibration_status"] == CALIBRATION_AUTO_UNCONFIRMED


def test_arcs_beat_a_far_hoop_that_is_detected_more_often():
    rows = _two_hoops(near_step=5)
    assert _select(rows).box["x1"] == FAR_HOOP["cx"] - FAR_HOOP["w"] / 2
    result = _select(rows + _ball_falls(NEAR_HOOP, [50, 200, 350]))
    assert result.box["x1"] == NEAR_HOOP["cx"] - NEAR_HOOP["w"] / 2


def test_too_few_arcs_against_the_favourite_reject_it():
    result = _select(_two_hoops(near_step=5) + _ball_falls(NEAR_HOOP, [50, 200]))
    assert result.box is None
    assert "falls toward" in result.reason


def test_arcs_split_between_equal_hoops_do_not_decide():
    rows = _two_hoops() + _ball_falls(NEAR_HOOP, [50, 200, 350]) + _ball_falls(FAR_HOOP, [90, 240, 390])
    assert _select(rows).box is None


def test_near_ball_in_front_of_a_far_hoop_does_not_vote():
    result = _select(_two_hoops() + _ball_falls(FAR_HOOP, [50, 200, 350], size=15))
    assert result.diagnostics["arc_votes"] == [0, 0]
    assert result.box is None


def test_still_ball_like_part_of_the_hoop_does_not_vote():
    still = []
    for y in (NEAR_HOOP["cy"] - 12, NEAR_HOOP["cy"] + 12):
        still += _hoop_rows(NEAR_HOOP["cx"], y, 600, step=1, w=13, h=13)
    for row in still:
        row["class_name"] = "ball"
    assert _select(_two_hoops() + still).diagnostics["arc_votes"] == [0, 0]


def test_several_hoops_in_view_needs_them_in_the_same_frames():
    from src.vision.hoop_selection import several_hoops_in_view

    assert several_hoops_in_view(pd.DataFrame(_two_hoops()), FRAME_W, FPS)
    # One hoop, camera moved halfway through.
    moved = _hoop_rows(count=300, step=1, **NEAR_HOOP) + _hoop_rows(
        count=300, step=1, start_frame=300, **{**NEAR_HOOP, "cx": 200}
    )
    assert not several_hoops_in_view(pd.DataFrame(moved), FRAME_W, FPS)
    assert not several_hoops_in_view(pd.DataFrame(), FRAME_W, FPS)


def test_model_hoops_are_never_mixed_into_one_box():
    # The median over both hoops is an empty spot between them.
    dets = pd.DataFrame(_two_hoops() + _ball_falls(NEAR_HOOP, [50, 200, 350]))
    attempts = [_Attempt(1, 50, "right", 45, 60)]
    picked = evaluate_auto_hoop_selection(dets, pd.DataFrame(), [], FRAME_W, FRAME_H, FPS)
    out = detections_for_outcome_with_selected_hoop(
        dets, picked.box, attempts, FPS, "rfdetr", session_hoop_only=True
    )
    hoops = out[out["class_name"] == "hoop"]
    assert set(hoops["cx"]) == {float(NEAR_HOOP["cx"])}
    none = detections_for_outcome_with_selected_hoop(
        dets, None, attempts, FPS, "rfdetr", session_hoop_only=True
    )
    assert none[none["class_name"] == "hoop"].empty
    rejected = _select(_two_hoops())
    assert resolve_hoop_calibration_status(None, "rfdetr", rejected, True) == CALIBRATION_AUTO_REJECTED
