"""Thin wrapper around ``src/`` so the worker has two calls to make (and tests two to fake).

The analysis mirrors the Streamlit "confirm hoop and lock to this video" path in
``app.py``: the confirmed box becomes a ``locked_calibration`` made with
``make_locked_calibration(video_id, preview_w, preview_h, box, proposal)`` and
``process_video`` runs with ``manual_hoop_box=None``, ``auto_hoop_confirmed=False``
and the sidebar defaults. Without a confirmed hoop nothing is locked, so every
outcome stays ``uncertain`` exactly as in the Streamlit app.

Heavy imports (MediaPipe, OpenCV pipeline) happen inside the functions so the
API process starts fast.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Callable, Dict, Optional

os.environ.setdefault("MPLBACKEND", "Agg")  # pipeline plots from a worker thread

PREVIEW_FRAME_NAME = "preview.jpg"


def file_sha256(path: Path, chunk: int = 1024 * 1024) -> str:
    """sha256 of a file read in chunks (same value as hashing its bytes)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def open_frames(video_path: Path, max_frames: Optional[int] = None):
    """``(metadata, frame iterator)`` for a file on disk; the iterator releases the capture."""
    from src.input.video_capture import VideoCapture

    cap = VideoCapture(str(video_path), max_frames=max_frames)

    def _iter():
        try:
            yield from cap.frames()
        finally:
            cap.release()

    return cap.metadata, _iter()


def run_preview(video_path: Path, frame_dest: Path) -> Dict[str, object]:
    """Sample frames, propose a hoop, write one display frame JPEG to ``frame_dest``."""
    from server.app.media import PREVIEW_JPEG_QUALITY, write_jpeg
    from src.vision.setup_preview import build_setup_preview

    video_bytes = Path(video_path).read_bytes()
    try:
        pv = build_setup_preview(video_bytes, tmp_dir=Path(frame_dest).parent)
    except ValueError as exc:
        raise ValueError(
            f"Could not read this video ({exc}). Try exporting it as MP4 (H.264) and upload again."
        ) from exc
    # The middle display frame is the most representative view of the hoop.
    frame = pv.display_frames[len(pv.display_frames) // 2][1]
    write_jpeg(frame, frame_dest, quality=PREVIEW_JPEG_QUALITY)
    proposed = pv.proposed_box
    proposed = {k: round(float(proposed[k]), 1) for k in ("x1", "y1", "x2", "y2")} if proposed else None
    if proposed:
        reason = (
            "Automatic hoop estimate from sampled frames. It is not confirmed until you "
            "check that the box sits on the rim and confirm it."
        )
    else:
        reason = (
            f"No automatic hoop was accepted ({pv.selection.reason or 'not enough evidence'}). "
            "Draw a box around the rim, or skip and every shot will stay uncertain."
        )
    fps = float(pv.fps) if pv.fps else None
    duration = round(pv.frame_count / fps, 2) if fps and pv.frame_count > 0 else None
    return {
        "video_sha256": pv.video_id,
        "frame_w": int(pv.frame_w),
        "frame_h": int(pv.frame_h),
        "fps": fps,
        "frame_count": int(pv.frame_count) if pv.frame_count > 0 else None,
        "duration_s": duration,
        "proposed_hoop": proposed,
        "starting_box": {k: round(float(v), 1) for k, v in pv.starting_box.items()},
        "proposal_reason": reason,
    }


def run_analysis(
    video_path: Path,
    out_dir: Path,
    *,
    hoop: Optional[Dict[str, float]],
    proposed_hoop: Optional[Dict[str, float]],
    preview_frame_w: Optional[int],
    preview_frame_h: Optional[int],
    max_frames: Optional[int] = None,
    yolo_model_path: Optional[str] = None,
    progress_cb: Optional[Callable[[float], None]] = None,
) -> Dict[str, object]:
    """Run the full pipeline; write artifacts under ``out_dir``.

    Returns ``artifact_dir`` (the SessionStore folder, with ``shots/*.mp4`` review
    clips and ``annotated_video.mp4``), ``thumbs`` ({shot_id: jpg path}) and video facts.
    """
    from server.app.media import write_thumbnail
    from src.pipeline.run import (
        DEFAULT_BALL_CONF_THRESHOLD,
        DEFAULT_MODEL_PATH,
        DEFAULT_SHOT_COOLDOWN_SEC,
        USE_AUTO_RIM_FALLBACK,
        USE_BACKBOARD_FALLBACK,
        USE_ORANGE_BALL_FALLBACK,
        process_video,
        save_session_results,
    )
    from src.storage.session_store import SessionStore
    from src.utils.frames import as_frame_map
    from src.vision.setup_preview import make_locked_calibration

    video_path = Path(video_path)
    video_id = file_sha256(video_path)
    lock = None
    if hoop is not None:
        lock = make_locked_calibration(
            video_id, int(preview_frame_w), int(preview_frame_h), hoop, proposed_hoop
        )
    if yolo_model_path is None and DEFAULT_MODEL_PATH.exists():
        yolo_model_path = str(DEFAULT_MODEL_PATH)

    # Streaming path (same as ``run_video_file`` / ``app.py``): the pipeline
    # decodes the file once for analysis and once more to render the annotated
    # video, keeping only the frames the per-shot exports need. The video is
    # read straight from disk, never loaded into memory as bytes.
    metadata, frame_iter = open_frames(video_path, max_frames=max_frames)

    def reopen_frames():
        return open_frames(video_path, max_frames=max_frames)[1]

    result = process_video(
        frame_iter,
        metadata,
        progress_callback=progress_cb,
        max_frames=max_frames,
        shot_cooldown_sec=DEFAULT_SHOT_COOLDOWN_SEC,
        yolo_model_path=yolo_model_path,
        ball_conf_threshold=DEFAULT_BALL_CONF_THRESHOLD,
        manual_hoop_box=None,
        manual_rim_zone=None,
        use_auto_rim_fallback=USE_AUTO_RIM_FALLBACK,
        show_debug_overlays=False,
        auto_hoop_confirmed=False,
        video_id=video_id,
        reviewed_hoop=None,
        locked_calibration=lock,
        use_orange_ball_fallback=USE_ORANGE_BALL_FALLBACK,
        use_backboard_fallback=USE_BACKBOARD_FALLBACK,
        reopen_frames=reopen_frames,
        # The caller deletes out_dir, and with it the pipeline's own copy of the video.
        work_dir=Path(out_dir),
    )
    try:
        store = SessionStore(base_dir=Path(out_dir))
        save_session_results(result, metadata, store)

        thumbs: Dict[int, Path] = {}
        # RetainedFrames (a lazy JPEG-backed map): index it, do not copy it.
        frames = as_frame_map(result.get("frames_buffer"))
        for attempt in result.get("grouped_attempts") or []:
            frame = frames.get(int(attempt.peak_frame))
            if frame is None:
                continue
            sid = int(attempt.shot_id)
            thumbs[sid] = write_thumbnail(frame, store.path / "thumbs" / f"shot_{sid:03d}.jpg")
        return {
            "artifact_dir": store.path,
            "thumbs": thumbs,
            "fps": float(metadata.fps),
            "frame_count": int(metadata.frame_count) if metadata.frame_count > 0 else None,
            "frames_done": int(result.get("frames_done") or 0),
            "frame_w": int(metadata.width),
            "frame_h": int(metadata.height),
            "hoop_calibration_status": result.get("hoop_calibration_status"),
            "outcomes_enabled": bool(result.get("outcomes_enabled")),
        }
    finally:
        # Frames dominate memory; drop them before returning to the worker loop.
        result.pop("frames_buffer", None)
        result.clear()


def probe_video(video_path: Path):
    """Size / fps / frame count / duration of an uploaded file (``uploads.VideoProbe``).

    Raises ``ValueError`` when OpenCV cannot decode a frame.
    """
    from server.app.uploads import probe_video as _probe

    return _probe(Path(video_path))
