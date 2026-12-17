"""Video metadata: fps, rotation, orientation, slow-motion suspicion."""

from __future__ import annotations

import math
import struct
from pathlib import Path

import cv2
import numpy as np
import pytest

from src.input.video_capture import (
    VideoCapture,
    VideoMeta,
    VideoMetadata,
    derive_orientation,
    fps_suspect_reason,
    frames_from_bytes,
    normalize_rotation,
    rotate_frame,
)

# 16.16 fixed-point display matrices (a, b, u, c, d, v, x, y, w) as written in
# an MP4 ``tkhd`` box; phones store portrait recordings this way.
_MATRICES = {
    90: (0, 65536, 0, -65536, 0, 0, 0, 0, 1 << 30),
    180: (-65536, 0, 0, 0, -65536, 0, 0, 0, 1 << 30),
    270: (0, -65536, 0, 65536, 0, 0, 0, 0, 1 << 30),
}


def _write_clip(path: Path, rotation: int = 0, fps: float = 30.0, size=(64, 48), n=6) -> Path:
    """Landscape clip with a red block top-left; optional rotation metadata."""
    w, h = size
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    assert writer.isOpened()
    for _ in range(n):
        f = np.zeros((h, w, 3), np.uint8)
        f[: h // 4, : w // 3] = (0, 0, 255)
        writer.write(f)
    writer.release()
    if rotation:
        data = bytearray(path.read_bytes())
        i = data.find(b"tkhd")
        assert i > 0 and data[i + 4] == 0  # version-0 track header
        off = i - 4 + 48  # matrix offset within a version-0 tkhd box
        data[off : off + 36] = struct.pack(">9i", *_MATRICES[rotation])
        path.write_bytes(bytes(data))
    return path


def _red_centroid(frame):
    ys, xs = np.nonzero(frame[:, :, 2] > 200)
    return ys.mean() / frame.shape[0], xs.mean() / frame.shape[1]


def test_pure_orientation_and_rotation_helpers():
    assert derive_orientation(848, 478) == "landscape"
    assert derive_orientation(478, 850) == "portrait"
    assert derive_orientation(100, 100) == "square"
    assert derive_orientation(0, 100) is None
    assert normalize_rotation(90.0) == 90
    assert normalize_rotation(-90) == 270
    assert normalize_rotation(450) == 90
    assert normalize_rotation(0) == 0
    assert normalize_rotation(45) is None
    assert normalize_rotation(float("nan")) is None


def test_fps_suspect_flags_slow_motion_and_unreadable_fps():
    assert fps_suspect_reason(59.98) is None
    assert fps_suspect_reason(240.0) == "stored_fps_high_possible_slow_motion"
    assert fps_suspect_reason(120.0) == "stored_fps_high_possible_slow_motion"
    assert fps_suspect_reason(0.0) == "stored_fps_unreadable"
    assert fps_suspect_reason(float("nan")) == "stored_fps_unreadable"


def test_landscape_clip_metadata(tmp_path):
    p = _write_clip(tmp_path / "land.mp4")
    with VideoCapture(str(p)) as cap:
        m = cap.metadata
        frames = list(cap.frames())
    assert isinstance(m, VideoMeta)
    assert (m.width, m.height, m.frame_count) == (64, 48, 6)
    assert m.fps == pytest.approx(30.0)
    assert m.stored_fps == pytest.approx(30.0)
    assert m.rotation_deg == 0 and m.orientation == "landscape"
    assert not m.fps_suspect and m.fps_suspect_reason is None
    assert frames[0][1].shape == (48, 64, 3)


@pytest.mark.parametrize("rotation", [90, 270])
def test_portrait_phone_clip_comes_out_upright(tmp_path, rotation):
    p = _write_clip(tmp_path / f"r{rotation}.mp4", rotation=rotation)
    with VideoCapture(str(p)) as cap:
        m = cap.metadata
        frames = list(cap.frames())
    assert m.rotation_deg == rotation
    assert (m.coded_width, m.coded_height) == (64, 48)
    assert (m.width, m.height) == (48, 64)
    assert m.orientation == "portrait"
    assert m.rotation_applied_by in ("opencv_auto", "manual")
    assert frames and all(f.shape == (64, 48, 3) for _, f in frames)
    cy, cx = _red_centroid(frames[0][1])
    # 90 deg clockwise moves the top-left block to the top-right; 270 to bottom-left.
    if rotation == 90:
        assert cy < 0.5 and cx > 0.5
    else:
        assert cy > 0.5 and cx < 0.5


@pytest.mark.parametrize("rotation", [90, 180, 270])
def test_manual_rotation_matches_opencv_auto_rotation(tmp_path, rotation):
    p = _write_clip(tmp_path / f"m{rotation}.mp4", rotation=rotation)
    with VideoCapture(str(p)) as auto_cap:
        auto = [f for _, f in auto_cap.frames()]
    with VideoCapture(str(p), auto_rotate=False) as man_cap:
        m = man_cap.metadata
        manual = [f for _, f in man_cap.frames()]
    assert m.rotation_applied_by == "manual"
    assert (m.width, m.height) == (auto[0].shape[1], auto[0].shape[0])
    assert len(auto) == len(manual)
    for a, b in zip(auto, manual):
        assert a.shape == b.shape
        assert np.abs(a.astype(int) - b.astype(int)).max() <= 2


def test_rotate_frame_is_identity_for_zero_and_unknown():
    f = np.arange(24, dtype=np.uint8).reshape(2, 4, 3)
    assert rotate_frame(f, 0) is f
    assert rotate_frame(f, None) is f
    assert rotate_frame(f, 90).shape == (4, 2, 3)


def test_high_stored_fps_is_flagged_as_possible_slow_motion(tmp_path):
    p = _write_clip(tmp_path / "slomo.mp4", fps=240.0)
    with VideoCapture(str(p)) as cap:
        m = cap.metadata
    assert m.stored_fps == pytest.approx(240.0)
    assert m.fps_suspect and m.fps_suspect_reason == "stored_fps_high_possible_slow_motion"
    d = m.to_metrics_dict()
    assert d["capture_fps"] is None
    assert d["orientation"] == "landscape" and d["video_fps_suspect"] is True


def test_metrics_dict_for_normal_clip(tmp_path):
    p = _write_clip(tmp_path / "ok.mp4", rotation=90)
    with VideoCapture(str(p)) as cap:
        d = cap.metadata.to_metrics_dict()
    assert d["capture_fps"] == pytest.approx(30.0)
    assert d["capture_fps_source"] == "container_fps"
    assert d["orientation"] == "portrait" and d["video_rotation_deg"] == 90
    assert all(not (isinstance(v, float) and math.isnan(v)) for v in d.values())


def test_frames_from_bytes_and_legacy_metadata_name(tmp_path):
    p = _write_clip(tmp_path / "b.mp4", rotation=90)
    meta, it = frames_from_bytes(p.read_bytes(), max_frames=3)
    frames = list(it)
    assert len(frames) == 3 and frames[0][1].shape == (64, 48, 3)
    assert meta.orientation == "portrait" and meta.source
    legacy = VideoMetadata(width=10, height=20, fps=30.0, frame_count=5, source="x")
    assert legacy.orientation == "portrait" and legacy.rotation_deg == 0


class _FakeCap:
    """Reports rotation metadata and auto-rotation support but yields unrotated frames."""

    def __init__(self, *_args, **_kwargs):
        self._left = 3
        self._props = {
            cv2.CAP_PROP_FRAME_WIDTH: 64.0,
            cv2.CAP_PROP_FRAME_HEIGHT: 48.0,
            cv2.CAP_PROP_ORIENTATION_META: 90.0,
            cv2.CAP_PROP_ORIENTATION_AUTO: 1.0,
            cv2.CAP_PROP_FPS: 0.0,
            cv2.CAP_PROP_FRAME_COUNT: 3.0,
        }

    def isOpened(self):
        return True

    def set(self, prop, value):
        self._props[prop] = float(value)
        return True

    def get(self, prop):
        return self._props.get(prop, 0.0)

    def read(self):
        if self._left == 0:
            return False, None
        self._left -= 1
        f = np.zeros((48, 64, 3), np.uint8)
        f[:12, :20] = (0, 0, 255)
        return True, f

    def release(self):
        pass


def test_manual_rotation_is_applied_when_opencv_does_not_rotate(monkeypatch):
    monkeypatch.setattr(cv2, "VideoCapture", _FakeCap)
    with VideoCapture("fake.mp4") as cap:
        m = cap.metadata
        frames = list(cap.frames())
    assert len(frames) == 3 and all(f.shape == (64, 48, 3) for _, f in frames)
    assert m.rotation_applied_by == "manual"
    assert (m.width, m.height) == (48, 64) and m.orientation == "portrait"
    # Unreadable stored fps: pipeline fps falls back to 30 and the file is flagged.
    assert m.fps == 30.0 and m.stored_fps == 0.0
    assert m.fps_suspect and m.fps_suspect_reason == "stored_fps_unreadable"
    assert m.to_metrics_dict()["capture_fps"] is None
    assert m.to_metrics_dict()["stored_fps"] is None
