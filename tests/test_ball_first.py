"""Ball-first shot attempts on synthetic ball tracks."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from src.analysis import ball_first
from src.analysis.ball_first import ball_first_attempts, resolve_shot_attempts
from src.analysis.ball_tracker import track_ball
from src.analysis.make_miss_detector import detect_shot_outcomes

RIM = {"x1": 300.0, "y1": 100.0, "x2": 330.0, "y2": 110.0}
RIM_W = 30.0
RIM_X = 315.0
G = 21.5 * RIM_W  # gravity in px/s^2 at the rim's depth
FLOOR_Y = 100.0 + 6.7 * RIM_W


def held(x, y, sec, fps):
    return [(x, y)] * int(round(sec * fps))


def push(x, y0, y1, speed, fps):
    """Ball pushed up from rest at y0, reaching `speed` (px/s upward) at y1."""
    t_end = 2 * (y0 - y1) / speed
    n = int(round(t_end * fps))
    return [(x, y0 - 0.5 * (speed / t_end) * (i / fps) ** 2) for i in range(1, n + 1)]


def flight(x0, y0, x1, y1, speed, fps):
    """Free flight upward at `speed` from (x0, y0) until it falls to (x1, y1)."""
    t_end = (speed + np.sqrt(speed**2 + 2 * G * (y1 - y0))) / G
    n = int(round(t_end * fps))
    ts = [min(i / fps, t_end) for i in range(1, n + 1)]
    return [(x0 + (x1 - x0) * t / t_end, y0 - speed * t + 0.5 * G * t * t) for t in ts]


def shot(fps, target_x=RIM_X, start_x=120.0):
    """A held ball, pushed and released, falling to rim height. Returns points, release index."""
    y0, y1, speed = 200.0, 140.0, 330.0
    pre = held(start_x, y0, 0.5, fps) + push(start_x, y0, y1, speed, fps)
    return pre + flight(start_x, y1, target_x, 110.0, speed, fps), len(pre) - 1


def fall(x, y0, y1, vy, fps):
    """Straight fall from y0 to y1 starting at vy px/s downward."""
    out, y, t = [], y0, 0
    while True:
        t += 1
        y = y0 + vy * t / fps + 0.5 * G * (t / fps) ** 2
        if y >= y1:
            return out + [(x, y1)]
        out.append((x, y))


def through_net(fps):
    """A make: the net slows the ball to 130 px/s, then it falls freely to the floor."""
    y0, net_bottom, speed = 108.0, 145.0, 130.0
    n = int((net_bottom - y0) / speed * fps)
    net = [(RIM_X, y0 + speed * i / fps) for i in range(1, n + 1)]
    return net + fall(RIM_X, net[-1][1], FLOOR_Y, speed, fps)


def frames(points, fps, jitter=0.0, seed=0):
    rng = np.random.default_rng(seed)
    rows = [
        {
            "frame_index": i,
            "time_sec": i / fps,
            "class_name": "ball",
            "confidence": 0.8,
            "cx": p[0] + rng.normal(0, jitter),
            "cy": p[1] + rng.normal(0, jitter),
            "width": 15.0,
            "height": 15.0,
        }
        for i, p in enumerate(points)
        if p is not None
    ]
    return pd.DataFrame(rows)


def attempts_of(points, fps, pose=None, jitter=0.0, seed=0):
    dets = frames(points, fps, jitter, seed)
    track = track_ball(dets, fps, frame_size=(640, 480))
    return ball_first_attempts(track, dets, RIM, fps, pose_df=pose)


def pose_rows(points, holds_until, side="right", start=0):
    """Wrist one palm below the ball while it is held, then left behind."""
    other = "left" if side == "right" else "right"
    rows = []
    for i in range(start, len(points)):
        x, y = points[min(i, holds_until)]
        rows.append(
            {
                "frame_index": i,
                f"{side}_wrist_x": x,
                f"{side}_wrist_y": y + 10,
                f"{side}_wrist_vis": 0.9,
                f"{other}_wrist_x": x - 30,
                f"{other}_wrist_y": y + 25,
                f"{other}_wrist_vis": 0.9,
            }
        )
    return pd.DataFrame(rows)


@pytest.mark.parametrize("fps", [30.0, 60.0])
@pytest.mark.parametrize("jitter", [0.0, 0.6])
def test_release_is_found_from_the_ball_alone(fps, jitter):
    pts, release = shot(fps)
    for seed in range(5):
        found = attempts_of(pts, fps, jitter=jitter, seed=seed)
        assert len(found) == 1
        a = found[0]
        assert abs(a.peak_frame - release) <= 0.1 * fps
        assert a.start_frame <= a.peak_frame < a.rim_frame <= a.end_frame
        assert a.shooting_side == "unknown"
        assert a.release_source == "ball_speed"
        assert a.to_dict()["max_confidence"] is None  # unknown, not zero


@pytest.mark.parametrize("side", ["left", "right"])
def test_pose_names_the_hand_and_sharpens_the_release(side):
    pts, release = shot(60.0)
    (a,) = attempts_of(pts, 60.0, pose=pose_rows(pts, release, side))
    assert a.shooting_side == side
    assert a.release_source == "ball_leaves_wrist"
    assert release <= a.peak_frame <= release + 2


def test_pose_that_drops_out_at_the_release_does_not_move_it():
    pts, release = shot(60.0)
    pose = pose_rows(pts, release)
    pose = pose[(pose["frame_index"] < release - 6) | (pose["frame_index"] > release + 4)]
    (a,) = attempts_of(pts, 60.0, pose=pose)
    assert a.release_source == "ball_speed"


def test_a_wrong_pose_can_neither_add_nor_remove_a_shot():
    pts, _ = shot(60.0)
    pose = pose_rows([(600.0, 400.0)] * len(pts), len(pts))
    (a,) = attempts_of(pts, 60.0, pose=pose)
    assert a.shooting_side == "unknown"


def test_dribble_and_pump_fake_below_the_rim_are_not_shots():
    fps = 60.0
    dribble = []
    for _ in range(5):
        down = fall(150.0, 200.0, FLOOR_Y, 200.0, fps)
        dribble += down + down[::-1]
    fake = push(150.0, 200.0, 140.0, 250.0, fps)
    assert attempts_of(dribble + fake + fake[::-1], fps) == []


@pytest.mark.parametrize("wobble", [0.0, 3.0])
def test_a_ball_fixed_on_the_hoop_is_not_a_shot(wobble):
    pts = [(RIM_X + 10 + wobble * np.sin(i / 4), 95.0) for i in range(300)]
    assert attempts_of(pts, 60.0) == []


def test_a_ball_fixed_on_the_hoop_does_not_hide_the_real_shot():
    fps = 60.0
    pts, release = shot(fps)
    static = [(RIM_X + 10, 95.0)] * 40 + [None] * 40
    found = attempts_of(static + pts, fps)
    assert len(found) == 1
    assert abs(found[0].peak_frame - (release + len(static))) <= 6


def test_airball_beside_the_rim_is_an_attempt_and_a_far_lob_is_not():
    near, _ = shot(60.0, target_x=RIM_X - 1.5 * RIM_W)
    far, _ = shot(60.0, target_x=RIM_X - 5 * RIM_W)
    assert len(attempts_of(near, 60.0)) == 1
    assert attempts_of(far, 60.0) == []


def test_rim_rattle_and_floor_bounce_stay_one_shot():
    fps = 60.0
    pts, release = shot(fps)
    up = flight(RIM_X - 5, 99.0, RIM_X + 6, 99.0, 100.0, fps)
    down = fall(RIM_X + 10, 99.0, FLOOR_Y, 60.0, fps)
    # A hard floor bounce that climbs back above the rim line beside the hoop.
    bounce = flight(RIM_X + 10, FLOOR_Y, RIM_X + 25, FLOOR_Y, 17.5 * RIM_W, fps)
    found = attempts_of(pts + up + down + bounce, fps)
    assert [abs(a.peak_frame - release) <= 6 for a in found] == [True]


def test_putback_is_a_second_shot():
    fps = 60.0
    pts, release = shot(fps)
    catch = fall(RIM_X - 25, 105.0, 200.0, 100.0, fps)
    again = held(RIM_X - 25, 200.0, 0.3, fps) + push(RIM_X - 25, 200.0, 140.0, 330.0, fps)
    second_release = len(pts + catch + again) - 1
    found = attempts_of(pts + catch + again + flight(RIM_X - 25, 140.0, RIM_X, 110.0, 330.0, fps), fps)
    assert [a.shot_id for a in found] == [1, 2]
    assert abs(found[0].peak_frame - release) <= 6
    assert abs(found[1].peak_frame - second_release) <= 6


def test_ball_first_seen_in_flight_is_still_a_shot():
    pts, release = shot(60.0)
    cut = release + 25  # past the fastest part of the rise
    (a,) = attempts_of([None] * cut + pts[cut:], 60.0)
    assert a.release_source == "ball_track_start"
    assert a.peak_frame >= cut


def test_release_is_recovered_when_the_tracker_sat_on_another_ball():
    fps = 60.0
    pts, release = shot(fps)
    dets = frames(pts, fps)
    other = dets[dets["frame_index"] <= release + 10].assign(cx=600.0, cy=400.0, confidence=0.95)
    both = pd.concat([dets, other], ignore_index=True)
    track = track_ball(both, fps, frame_size=(640, 480))
    (a,) = ball_first_attempts(track, both, RIM, fps)
    assert abs(a.peak_frame - release) <= 6


def test_make_is_called_without_any_pose():
    fps = 60.0
    pts, _ = shot(fps)
    pts = pts[:-1] + through_net(fps)
    dets = frames(pts, fps)
    track = track_ball(dets, fps, frame_size=(640, 480))
    shots = pd.DataFrame([a.to_dict() for a in ball_first_attempts(track, dets, RIM, fps)])
    out = detect_shot_outcomes(
        shots, track, dets, fps, manual_hoop_box=RIM, hoop_detection_method="manual_config",
        ball_detection_method="rfdetr", pose_df=pd.DataFrame(), hoop_box_kind="rim",
    )
    assert list(out["outcome"]) == ["made"]


@pytest.mark.parametrize(
    "rim, method, keep",
    [
        (None, "rfdetr", 1.0),
        (RIM, "orange_hsv_fallback", 1.0),
        (RIM, "none", 0.0),
        (RIM, "rfdetr", 0.1),
    ],
)
def test_pose_attempts_are_kept_when_the_ball_or_rim_is_unavailable(rim, method, keep):
    pts, _ = shot(60.0)
    dets = frames(pts, 60.0)
    dets = dets[dets["frame_index"] < keep * len(pts)]
    track = track_ball(dets, 60.0, frame_size=(640, 480))
    pose_attempts = [SimpleNamespace(shot_id=1)]
    got, note = resolve_shot_attempts(pose_attempts, track, dets, rim, 60.0, len(pts), method)
    assert got is pose_attempts
    assert "Ball-first detection not used" in note


def test_pose_only_attempts_are_dropped_when_the_ball_was_tracked_elsewhere():
    pts = [(150.0, 200.0 + 5 * np.sin(i / 9)) for i in range(200)]
    dets = frames(pts, 60.0)
    track = track_ball(dets, 60.0, frame_size=(640, 480))
    got, _ = resolve_shot_attempts(
        [SimpleNamespace(shot_id=1)], track, dets, RIM, 60.0, 200, "rfdetr"
    )
    assert got == []


def _run_pipeline(monkeypatch, hoop):
    from src.pipeline import run

    fps = 30.0
    pts, release = shot(fps)
    pts = pts[:-1] + through_net(fps)
    dets = frames(pts, fps)
    dets["x1"], dets["y1"] = dets["cx"] - 7, dets["cy"] - 7
    dets["x2"], dets["y2"] = dets["cx"] + 7, dets["cy"] + 7
    by_frame = {int(r["frame_index"]): r for r in dets.to_dict("records")}
    monkeypatch.setattr(
        run,
        "detect_frame_all",
        lambda frame, i, *a, **k: ([by_frame[i]], "rfdetr", "manual_config" if hoop else "none"),
    )
    monkeypatch.setattr(run, "load_ball_hoop_detector", lambda path: (None, ""))
    meta = SimpleNamespace(fps=fps, frame_count=len(pts), width=640, height=480)
    video = [(i, np.zeros((480, 640, 3), np.uint8)) for i in range(len(pts))]
    return run, meta, release, run.process_video(iter(video), meta, manual_hoop_box=hoop)


def test_pipeline_uses_the_ball_and_saves_a_session(monkeypatch, tmp_path):
    run, meta, release, result = _run_pipeline(monkeypatch, RIM)
    (a,) = result["grouped_attempts"]
    assert a.attempt_source == "ball_at_rim" and abs(a.peak_frame - release) <= 3
    assert result["metrics"].estimated_shot_attempts == 1
    assert list(result["outcomes_df"]["outcome"]) == ["made"]

    from src.storage.session_store import SessionStore

    store = run.save_session_results(result, meta, SessionStore(base_dir=tmp_path))
    saved = pd.read_csv(store.path / "shot_attempts.csv")
    assert {"shot_id", "peak_frame", "candidate_count", "attempt_source"} <= set(saved.columns)

    script = Path(__file__).resolve().parents[1] / "scripts" / "rescore_outcomes.py"
    spec = importlib.util.spec_from_file_location("rescore_outcomes", script)
    rescore = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rescore)
    again = rescore.recompute_attempts(store.path, RIM, meta.fps, "rim")
    assert list(again["peak_frame"]) == [a.peak_frame]
    assert list(rescore.rescore(store.path, RIM, meta.fps, "rim", again)["outcome"]) == ["made"]


def test_pipeline_without_a_confirmed_rim_keeps_pose_attempts(monkeypatch):
    _, _, _, result = _run_pipeline(monkeypatch, None)
    assert result["grouped_attempts"] == []  # no pose in blank frames
    assert "no confirmed rim" in result["metrics"].to_dict()["shot_detection_note"]


def test_nothing_depends_on_picture_size():
    pts, _ = shot(60.0)
    dets = frames(pts, 60.0)
    big = dets.assign(cx=dets["cx"] * 3, cy=dets["cy"] * 3, width=45.0, height=45.0)
    big_rim = {k: v * 3 for k, v in RIM.items()}
    small = ball_first_attempts(track_ball(dets, 60.0, frame_size=(640, 480)), dets, RIM, 60.0)
    large = ball_first_attempts(
        track_ball(big, 60.0, frame_size=(1920, 1440)), big, big_rim, 60.0
    )
    assert [(a.start_frame, a.peak_frame, a.rim_frame) for a in small] == [
        (a.start_frame, a.peak_frame, a.rim_frame) for a in large
    ]
    assert ball_first.RIM_REACH_RIM_WIDTHS > 1
