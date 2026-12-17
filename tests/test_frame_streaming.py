"""The pipeline can run without holding every decoded frame in memory."""

from __future__ import annotations

from types import SimpleNamespace

import cv2
import numpy as np
import pandas as pd
import pytest

from src.pipeline.frame_store import RetainedFrames, retained_frame_indices
from src.utils.frames import as_frame_map, total_frames_of


def _frames(n=24, w=96, h=64):
    for i in range(n):
        frame = np.full((h, w, 3), (i * 7) % 255, dtype=np.uint8)
        cv2.putText(frame, str(i), (5, 40), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
        yield i, frame


def _attempt(shot_id, start, end, peak):
    return SimpleNamespace(shot_id=shot_id, start_frame=start, end_frame=end, peak_frame=peak)


def test_retained_frames_round_trip_and_mapping_behaviour():
    store = RetainedFrames(total_frames=10)
    frame = np.zeros((40, 60, 3), dtype=np.uint8)
    frame[10:30, 20:40] = (0, 128, 255)
    store.add(3, frame)
    assert 3 in store and 4 not in store
    assert len(store) == 1 and list(store) == [3]
    assert store.get(4) is None
    decoded = store[3]
    assert decoded.shape == frame.shape
    assert np.abs(decoded.astype(int) - frame.astype(int)).mean() < 3.0
    assert store.encoded_bytes < frame.nbytes
    assert total_frames_of(store) == 10
    assert as_frame_map(store) is store


def test_legacy_pairs_still_accepted():
    pairs = [(0, np.zeros((2, 2, 3), np.uint8)), (4, np.ones((2, 2, 3), np.uint8))]
    assert set(as_frame_map(pairs)) == {0, 4}
    assert total_frames_of(pairs) == 5
    assert total_frames_of(None) == 0


def test_retained_indices_cover_review_outcome_and_peak_windows():
    fps = 10.0
    attempts = [_attempt(1, 20, 24, 22)]
    outcomes = pd.DataFrame(
        [{"shot_id": 1, "search_start_frame": 18, "search_end_frame": 60}]
    )
    keep = retained_frame_indices(attempts, outcomes, fps, total_frames=50)
    # review window: 0.75 s before start (8 frames) to 1.5 s after end (15 frames)
    assert set(range(12, 40)) <= keep
    # outcome search window clipped to the processed frames
    assert set(range(18, 50)) <= keep
    assert max(keep) == 49 and min(keep) == 12
    assert retained_frame_indices([], outcomes, fps, total_frames=50) == set()


def test_process_video_streaming_matches_buffered_and_does_not_buffer(tmp_path):
    from src.pipeline.run import process_video

    meta = SimpleNamespace(width=96, height=64, fps=10.0, frame_count=24, source="synthetic")
    opened = []

    def reopen():
        opened.append(1)
        return _frames()

    streamed = process_video(_frames(), meta, reopen_frames=reopen, use_auto_rim_fallback=False)
    buffered = process_video(_frames(), meta, use_auto_rim_fallback=False)

    assert opened == [1]
    assert isinstance(streamed["frames_buffer"], RetainedFrames)
    assert streamed["total_frames"] == buffered["total_frames"] == 24
    assert len(buffered["frames_buffer"]) == 24

    def read_all(path):
        cap = cv2.VideoCapture(str(path))
        out = []
        while True:
            ok, f = cap.read()
            if not ok:
                break
            out.append(f)
        cap.release()
        return out

    a = read_all(streamed["annotated_video_path"])
    b = read_all(buffered["annotated_video_path"])
    assert len(a) == len(b) == 24
    assert all(np.array_equal(x, y) for x, y in zip(a, b))


def test_process_video_rejects_mismatched_reopen():
    from src.pipeline.run import process_video

    meta = SimpleNamespace(width=96, height=64, fps=10.0, frame_count=24, source="synthetic")

    def reopen():
        return ((i + 1000, f) for i, f in _frames())

    with pytest.raises(RuntimeError, match="reopen_frames"):
        process_video(_frames(), meta, reopen_frames=reopen, use_auto_rim_fallback=False)


def test_review_clips_from_retained_frames_match_full_buffer(tmp_path):
    from src.reporting.shot_review import export_shot_review_clips

    fps = 10.0
    pairs = list(_frames(n=60))
    attempts = [_attempt(1, 20, 24, 22)]
    keep = retained_frame_indices(attempts, None, fps, total_frames=60)
    retained = RetainedFrames(total_frames=60)
    for fi, frame in pairs:
        if fi in keep:
            retained.add(fi, frame)
    assert len(retained) < len(pairs)

    def clip_len(frames, out):
        from src.vision.pose_tracker import FramePose

        poses = [FramePose(frame_index=i, detected=False) for i in range(60)]
        paths = export_shot_review_clips(frames, poses, attempts, None, {}, out, fps)
        cap = cv2.VideoCapture(str(paths[0]))
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        cap.release()
        return n

    assert clip_len(retained, tmp_path / "a") == clip_len(pairs, tmp_path / "b") == 28
