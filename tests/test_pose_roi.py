"""Pose coverage for a small player on a fixed camera (ROI retry, no new model)."""

from types import SimpleNamespace

import numpy as np

from src.vision.person_roi import PersonROIProposer, Roi, expand_roi
from src.vision.pose_tracker import PoseTracker

W, H = 478, 850  # the failing recording is portrait 478x850


def _background():
    rng = np.random.default_rng(0)
    return (rng.integers(90, 130, size=(H, W, 3))).astype(np.uint8)


def _frame_with_person(x, y, w=34, h=90):
    f = _background()
    f[y : y + h, x : x + w] = (220, 220, 235)
    return f


class _Lm:
    def __init__(self, x, y, vis=0.9):
        self.x, self.y, self.z, self.visibility = x, y, 0.0, vis


def _lms(layout):
    pts = [_Lm(0.5, 0.5, 0.0) for _ in range(33)]
    for idx, (x, y) in layout.items():
        pts[idx] = _Lm(x, y)
    return SimpleNamespace(landmark=pts)


# normalized positions inside whatever image the pose model was given
LAYOUT = {
    0: (0.5, 0.12), 11: (0.38, 0.28), 12: (0.62, 0.28), 13: (0.3, 0.42), 14: (0.7, 0.42),
    15: (0.3, 0.55), 16: (0.7, 0.55), 23: (0.42, 0.55), 24: (0.58, 0.55),
    25: (0.42, 0.75), 26: (0.58, 0.75),
}


class _NoPose:
    def process(self, rgb):
        return SimpleNamespace(pose_landmarks=None)

    def close(self):
        pass


class _FixedPose:
    def __init__(self):
        self.calls = []

    def process(self, rgb):
        self.calls.append(rgb.shape)
        return SimpleNamespace(pose_landmarks=_lms(LAYOUT))

    def close(self):
        pass


def _warm_tracker(roi_pose, full_pose=None):
    t = PoseTracker(
        full_pose=full_pose or _NoPose(),
        roi_pose=roi_pose,
        roi_proposer=PersonROIProposer(warmup_frames=5),
    )
    for i in range(6):
        t.process(i, _background())
    return t


def test_missed_small_player_is_recovered_and_mapped_to_full_frame_coordinates():
    # The full-frame model misses the ~90 px player. The crop retry must find
    # the player and report landmarks in FULL-FRAME pixels, on the player.
    roi_pose = _FixedPose()
    t = _warm_tracker(roi_pose)
    px, py = 300, 420
    pose = None
    for i in range(6, 12):
        pose = t.process(i, _frame_with_person(px, py))
    assert pose.detected and pose.source == "roi"
    assert pose.failure_reason is None
    # The pose model received an enlarged crop, not the 478x850 frame.
    assert roi_pose.calls and roi_pose.calls[-1][0] >= 400
    sh = pose.landmarks["left_shoulder"], pose.landmarks["right_shoulder"]
    cx = (sh[0].x + sh[1].x) / 2
    cy = (sh[0].y + sh[1].y) / 2
    assert px - 20 <= cx <= px + 34 + 20 and py - 30 <= cy <= py + 90 + 30
    assert pose.roi is not None
    row = pose.to_flat_dict()
    assert row["pose_source"] == "roi" and row["pose_roi_x1"] is not None


def test_full_frame_detection_is_unchanged_and_not_offset():
    t = _warm_tracker(_FixedPose(), full_pose=_FixedPose())
    pose = t.process(7, _frame_with_person(300, 420))
    assert pose.detected and pose.source == "full_frame" and pose.roi is None
    # normalized 0.38 * 478 (no crop offset applied)
    assert abs(pose.landmarks["left_shoulder"].x - 0.38 * W) < 1e-6


def test_failure_reasons_distinguish_no_person_from_pose_failure():
    roi_pose = _NoPose()
    t = _warm_tracker(roi_pose)
    empty = t.process(20, _background())
    assert not empty.detected and empty.failure_reason == "no_person_candidate"
    for i in range(21, 26):
        res = t.process(i, _frame_with_person(300, 420))
    assert not res.detected and res.failure_reason == "roi_pose_not_found"
    assert res.to_flat_dict()["pose_source"] == "none"


def test_roi_pose_off_the_player_is_rejected():
    class _Far:
        def process(self, rgb):
            far = {k: (0.9, 0.9) for k in LAYOUT}  # nowhere near the shoulders' region
            far[11], far[12] = (0.99, 0.99), (0.99, 0.99)
            lm = _lms(far)
            return SimpleNamespace(pose_landmarks=lm)

        def close(self):
            pass

    t = _warm_tracker(_Far())
    res = None
    for i in range(6, 12):
        res = t.process(i, _frame_with_person(300, 420))
    assert not res.detected and res.failure_reason == "roi_pose_rejected"


def test_proposer_ignores_global_scene_change_and_pads_inside_frame():
    p = PersonROIProposer(warmup_frames=3)
    for _ in range(4):
        p.observe(_background())
    assert p.observe(np.full((H, W, 3), 255, np.uint8)) is None  # whole-frame change
    roi = expand_roi(Roi(5, 5, 40, 95), W, H)
    assert roi.x1 == 0 and roi.y1 == 0 and roi.x2 <= W and roi.y2 <= H
