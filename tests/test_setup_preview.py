"""Setup preview: propose, adjust, lock to this video, reuse P0 protections."""

import cv2
import numpy as np
import pandas as pd
import pytest

from src.vision.hoop_selection import (
    CALIBRATION_AUTO_CONFIRMED,
    CALIBRATION_AUTO_UNCONFIRMED,
    CALIBRATION_MANUAL,
    hoop_confirmation_block_reason,
    resolve_hoop_calibration_status,
)
from src.vision.setup_preview import (
    SOURCE_AUTO_CONFIRMED,
    SOURCE_MANUAL,
    STALE_LOCK_REASON,
    build_setup_preview,
    calibration_source_for,
    draw_setup_overlay,
    locked_calibration_applies,
    make_locked_calibration,
    rim_line_geometry,
    sample_frame_indices,
    validate_hoop_box,
    video_fingerprint,
)

W, H = 320, 240
BOX = {"x1": 120.0, "y1": 40.0, "x2": 200.0, "y2": 110.0}


def _write_video(path, n=90, fps=30):
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (W, H))
    for i in range(n):
        f = np.full((H, W, 3), 60, np.uint8)
        cv2.circle(f, (30 + i, 200), 6, (0, 140, 255), -1)
        vw.write(f)
    vw.release()
    return path.read_bytes()


def _fake_detect(box):
    # One rim detection per sampled frame, exactly where the box is.
    def detect(frame, idx, t, **kwargs):
        x1, y1, x2, y2 = box["x1"], box["y1"], box["x2"], box["y2"]
        det = {
            "frame_index": idx, "time_sec": t, "class_name": "hoop", "confidence": 0.8,
            "x1": x1, "y1": y1, "x2": x2, "y2": y2,
            "cx": (x1 + x2) / 2, "cy": (y1 + y2) / 2, "width": x2 - x1, "height": y2 - y1,
        }
        return [det], "none", "auto_rim_fallback"

    return detect


def test_sample_indices_cover_the_video_without_the_ends():
    idx = sample_frame_indices(1000, 40)
    assert len(idx) == 40 and idx == sorted(idx)
    assert 0 < idx[0] < 50 and 950 < idx[-1] < 1000
    assert sample_frame_indices(0, 10) == [] and sample_frame_indices(5, 40) == [0, 1, 2, 3, 4]


def test_preview_needs_only_the_video_and_proposes_the_automatic_hoop(tmp_path):
    # No prior analysis exists: only the bytes of this video are given.
    data = _write_video(tmp_path / "v.mp4", n=240, fps=30)
    pv = build_setup_preview(data, n_samples=40, detect_fn=_fake_detect(BOX))
    assert pv.video_id == video_fingerprint(data)
    assert (pv.frame_w, pv.frame_h) == (W, H)
    assert pv.proposed_box is not None
    assert abs(pv.proposed_box["x1"] - BOX["x1"]) < 1
    assert pv.display_frames and pv.display_frames[0][1].shape == (H, W, 3)


def test_unsupported_proposal_is_rejected_and_not_confirmable_as_automatic(tmp_path):
    data = _write_video(tmp_path / "v.mp4", n=240, fps=30)
    nothing = lambda frame, idx, t, **kw: ([], "none", "none")
    pv = build_setup_preview(data, detect_fn=nothing)
    assert pv.proposed_box is None and pv.selection.reason
    # The starting box is only a place to start; confirming it can never be "automatic".
    lock = make_locked_calibration(pv.video_id, W, H, pv.starting_box, pv.proposed_box)
    assert lock["source"] == SOURCE_MANUAL


def test_rim_line_is_the_scoring_zone_top_edge_the_outcome_rules_use():
    geo = rim_line_geometry(BOX)
    assert geo["line"]["y"] == geo["zone"]["y1"]
    assert BOX["y1"] < geo["line"]["y"] < BOX["y2"]
    manual = {"x1": 130, "y1": 60, "x2": 190, "y2": 80}
    assert rim_line_geometry(BOX, manual)["line"]["y"] == 60.0
    frame = np.zeros((H, W, 3), np.uint8)
    out = draw_setup_overlay(frame, BOX)
    assert out.any() and not frame.any()  # drawn on a copy
    ly = int(round(geo["line"]["y"]))
    assert tuple(out[ly, int(geo["line"]["x1"]) + 5]) == (0, 255, 255)  # clear rim line


def test_manual_adjustment_changes_the_lock_source():
    proposal = dict(BOX)
    assert calibration_source_for(dict(BOX), proposal) == SOURCE_AUTO_CONFIRMED
    assert calibration_source_for({**BOX, "x1": BOX["x1"] + 1}, proposal) == SOURCE_AUTO_CONFIRMED
    assert calibration_source_for({**BOX, "y1": BOX["y1"] + 20}, proposal) == SOURCE_MANUAL
    assert calibration_source_for(dict(BOX), None) == SOURCE_MANUAL


def test_invalid_box_cannot_be_locked():
    for bad in (
        {"x1": 50, "y1": 10, "x2": 50, "y2": 90},  # zero width
        {"x1": -5, "y1": 10, "x2": 60, "y2": 90},  # outside frame
        {"x1": 10, "y1": 10, "x2": W + 20, "y2": 90},
    ):
        assert validate_hoop_box(bad, W, H)
        with pytest.raises(ValueError):
            make_locked_calibration("vid", W, H, bad, None)
    assert validate_hoop_box(BOX, W, H) is None


def test_lock_applies_only_to_the_video_and_frame_size_it_was_confirmed_for():
    lock = make_locked_calibration("video-a", W, H, BOX, BOX)
    assert locked_calibration_applies(lock, "video-a", W, H) == (True, None)
    # A different video, a different frame size, or no video identity must not reuse it.
    for vid, w, h in (("video-b", W, H), ("video-a", W + 1, H), ("video-a", W, H + 1), (None, W, H)):
        ok, why = locked_calibration_applies(lock, vid, w, h)
        assert not ok and why == STALE_LOCK_REASON
    assert locked_calibration_applies(None, "video-a", W, H) == (False, None)
    unconfirmed = {**lock, "confirmed": False}
    assert not locked_calibration_applies(unconfirmed, "video-a", W, H)[0]


def test_lock_reuses_the_p0_confirmation_statuses():
    # Confirmed automatic proposal -> user-confirmed status, outcomes allowed.
    # Adjusted box -> manual calibration. An unconfirmed estimate stays blocked.
    auto_lock = make_locked_calibration("v", W, H, BOX, BOX)
    manual_lock = make_locked_calibration("v", W, H, {**BOX, "y1": 60.0}, BOX)
    assert auto_lock["source"] == SOURCE_AUTO_CONFIRMED and manual_lock["source"] == SOURCE_MANUAL
    # app.process_video maps a lock to these existing statuses (manual box + override):
    assert resolve_hoop_calibration_status(manual_lock["box"], "manual_config", None) == CALIBRATION_MANUAL
    assert hoop_confirmation_block_reason(CALIBRATION_MANUAL) is None
    assert hoop_confirmation_block_reason(CALIBRATION_AUTO_CONFIRMED) is None
    assert "not confirmed by user" in hoop_confirmation_block_reason(CALIBRATION_AUTO_UNCONFIRMED)


def test_run_uses_a_valid_lock_and_ignores_a_stale_one_with_a_reason():
    from src.vision.setup_preview import resolve_locked_calibration

    sidebar_box = {"x1": 5.0, "y1": 5.0, "x2": 60.0, "y2": 60.0}
    auto_lock = make_locked_calibration("v", W, H, BOX, BOX)

    res = resolve_locked_calibration(auto_lock, sidebar_box, "v", W, H)
    assert res.applied and res.manual_hoop_box == {k: BOX[k] for k in BOX}
    assert res.stale_reason is None
    # confirmed automatic proposal keeps the user-confirmed status; manual stays manual
    assert res.status_override(CALIBRATION_MANUAL, CALIBRATION_AUTO_CONFIRMED) == CALIBRATION_AUTO_CONFIRMED
    manual_res = resolve_locked_calibration(
        make_locked_calibration("v", W, H, {**BOX, "y1": 60.0}, BOX), None, "v", W, H
    )
    assert manual_res.status_override(CALIBRATION_MANUAL, CALIBRATION_AUTO_CONFIRMED) == CALIBRATION_MANUAL

    # A lock from another video must not touch the run: the sidebar box (or none)
    # stays in force, the reason is reported, and no status is upgraded.
    stale = resolve_locked_calibration(auto_lock, sidebar_box, "other-video", W, H)
    assert not stale.applied and stale.manual_hoop_box == sidebar_box
    assert stale.stale_reason == STALE_LOCK_REASON
    assert stale.status_override(CALIBRATION_AUTO_UNCONFIRMED, CALIBRATION_AUTO_CONFIRMED) == CALIBRATION_AUTO_UNCONFIRMED
    none_res = resolve_locked_calibration(None, None, "v", W, H)
    assert not none_res.applied and none_res.stale_reason is None


def _rotated_copy(path, degrees):
    """Same frames, with a rotation flag written by ffmpeg (as a phone stores portrait video)."""
    import shutil
    import subprocess

    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg is not installed")
    out = path.with_name(f"r{degrees}.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(path), "-c", "copy"]
    if "display_rotation" in subprocess.run(["ffmpeg", "-h", "full"], capture_output=True, text=True).stdout:
        cmd = cmd[:4] + ["-display_rotation", str(degrees)] + cmd[4:]
    else:  # ffmpeg before 6.0 (Debian 12): the older tag, clockwise
        cmd += ["-metadata:s:v:0", f"rotate={(360 - degrees) % 360}"]
    subprocess.run(cmd + [str(out)], check=True, stdin=subprocess.DEVNULL)
    return out


@pytest.mark.parametrize("degrees", [0, 90, 180, 270])
def test_preview_frames_match_the_analysis_frames_of_a_rotated_phone_video(tmp_path, degrees):
    from src.input.video_capture import frames_from_bytes

    # Red top-left corner, so every orientation looks different.
    vw = cv2.VideoWriter(str(tmp_path / "v.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 30, (W, H))
    for _ in range(60):
        f = np.full((H, W, 3), 60, np.uint8)
        f[: H // 4, : W // 3] = (0, 0, 255)
        vw.write(f)
    vw.release()
    data = _rotated_copy(tmp_path / "v.mp4", degrees).read_bytes()
    meta, it = frames_from_bytes(data)
    analysis = dict(it)
    assert meta.rotation_deg in ({degrees, 360 - degrees} if degrees else {0})

    pv = build_setup_preview(data, n_samples=5, detect_fn=_fake_detect(BOX))
    assert (pv.frame_w, pv.frame_h) == (meta.width, meta.height)
    assert (pv.frame_w, pv.frame_h) == ((H, W) if degrees in (90, 270) else (W, H))
    assert len(pv.display_frames) == 3
    for idx, frame in pv.display_frames:
        assert frame.shape == analysis[idx].shape
        assert np.abs(frame.astype(int) - analysis[idx].astype(int)).mean() < 2

    # The confirmed box is accepted by the analysis instead of being dropped as stale.
    box = {"x1": 60.0, "y1": 40.0, "x2": 120.0, "y2": 90.0}
    lock = make_locked_calibration(pv.video_id, pv.frame_w, pv.frame_h, box, None)
    assert locked_calibration_applies(lock, video_fingerprint(data), meta.width, meta.height) == (True, None)
