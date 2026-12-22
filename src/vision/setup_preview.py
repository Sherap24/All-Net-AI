"""Setup preview: propose, review, adjust and lock a hoop calibration.

The preview samples a few dozen frames from the video itself, so it needs no
prior full-video run. It reuses the P0 hoop machinery:

* the proposal comes from ``evaluate_auto_hoop_selection`` (same evidence gates,
  same "no hoop beats a guessed hoop" behaviour);
* a proposal is only an estimate until the user confirms it, and a lock records
  *which* video and frame size it was confirmed for;
* a lock that does not match the video being analysed is ignored with an
  explicit reason, never applied silently.

The rim line drawn here is the top edge of the scoring zone that the made
basket rules use (``resolve_rim_scoring_zone``), so what the user reviews is
what the outcome logic evaluates.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
import pandas as pd

from src.input.video_capture import VideoCapture
from src.vision.ball_hoop_detector import detect_frame_all
from src.vision.hoop_selection import HoopSelection, evaluate_auto_hoop_selection
from src.vision.hoop_zones import resolve_rim_scoring_zone

SOURCE_AUTO_CONFIRMED = "auto_confirmed"  # user confirmed the automatic proposal as-is
SOURCE_MANUAL = "manual"  # user entered or adjusted the box

DEFAULT_SAMPLE_COUNT = 40
MIN_BOX_SIDE_PX = 8
BOX_UNCHANGED_TOLERANCE_PX = 2

STALE_LOCK_REASON = (
    "locked hoop calibration belongs to a different video or frame size; "
    "run the setup preview and confirm the hoop for this video"
)


def video_fingerprint(video_bytes: bytes) -> str:
    return hashlib.sha256(video_bytes).hexdigest()


def sample_frame_indices(frame_count: int, n: int = DEFAULT_SAMPLE_COUNT) -> List[int]:
    """Evenly spaced frame indices across the video, avoiding the very ends."""
    if frame_count <= 0 or n <= 0:
        return []
    n = min(n, frame_count)
    step = frame_count / float(n)
    return sorted({min(frame_count - 1, int(step * (i + 0.5))) for i in range(n)})


@dataclass
class SetupPreview:
    video_id: str
    frame_w: int
    frame_h: int
    fps: float
    frame_count: int
    sample_indices: List[int]
    selection: HoopSelection
    detections: pd.DataFrame
    display_frames: List[Tuple[int, np.ndarray]] = field(default_factory=list)

    @property
    def proposed_box(self) -> Optional[Dict[str, float]]:
        return self.selection.box

    @property
    def starting_box(self) -> Dict[str, float]:
        """Box to prefill the adjustment inputs with (never treated as confirmed)."""
        if self.selection.box is not None:
            return _plain_box(self.selection.box)
        cand = (self.selection.diagnostics or {}).get("candidate_box")
        if cand:
            return _plain_box(cand)
        w, h = self.frame_w, self.frame_h
        return {"x1": w * 0.35, "y1": h * 0.20, "x2": w * 0.65, "y2": h * 0.35}


def _plain_box(box: Dict[str, float]) -> Dict[str, float]:
    return {k: float(box[k]) for k in ("x1", "y1", "x2", "y2")}


def read_sample_frames(
    video_bytes: bytes, n: int = DEFAULT_SAMPLE_COUNT, tmp_dir: Optional[Path] = None
) -> Tuple[Dict[str, Any], List[Tuple[int, np.ndarray]]]:
    """Read ``n`` evenly spaced frames. Returns (metadata dict, [(index, BGR)]).

    Frames come from the same ``VideoCapture`` the analysis uses, so a phone
    video with a rotation flag has one orientation in both: the hoop box is
    confirmed in the coordinates it is later applied in.
    """
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".mp4", dir=tmp_dir)
    try:
        tmp.write(video_bytes)
        tmp.close()
        try:
            cap = VideoCapture(tmp.name)
        except ValueError:
            raise ValueError("Could not open the video for the setup preview") from None
        with cap:
            meta = {
                "width": cap.metadata.width,
                "height": cap.metadata.height,
                "fps": cap.metadata.fps,
                "frame_count": cap.metadata.frame_count,
            }
            if meta["frame_count"] <= 0:
                raise ValueError("The video does not report a frame count; cannot sample it")
            frames: List[Tuple[int, np.ndarray]] = []
            for idx in sample_frame_indices(meta["frame_count"], n):
                frame = cap.read_at(idx)
                if frame is not None:
                    frames.append((idx, frame))
        if frames:
            # Use the decoded size: it is the coordinate space of every later stage.
            meta["height"], meta["width"] = frames[0][1].shape[:2]
        return meta, frames
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass


def detect_hoops_in_frames(
    frames: Sequence[Tuple[int, np.ndarray]],
    fps: float,
    detect_fn: Optional[Callable[..., Any]] = None,
) -> pd.DataFrame:
    """Run the existing automatic rim detector on the sampled frames."""
    detect = detect_fn or detect_frame_all
    rows: List[Dict[str, Any]] = []
    for idx, frame in frames:
        dets, _, _ = detect(
            frame,
            idx,
            idx / fps if fps > 0 else 0.0,
            use_orange_fallback=False,
            manual_hoop_box=None,
            use_auto_rim_fallback=True,
        )
        rows.extend(dets)
    return pd.DataFrame(rows)


def build_setup_preview(
    video_bytes: bytes,
    n_samples: int = DEFAULT_SAMPLE_COUNT,
    n_display: int = 3,
    detect_fn: Optional[Callable[..., Any]] = None,
    tmp_dir: Optional[Path] = None,
) -> SetupPreview:
    """Sample frames and propose a hoop. Needs only the video, no prior analysis."""
    meta, frames = read_sample_frames(video_bytes, n_samples, tmp_dir)
    if not frames:
        raise ValueError("No frames could be read for the setup preview")
    detections = detect_hoops_in_frames(frames, meta["fps"], detect_fn)
    selection = evaluate_auto_hoop_selection(
        detections, None, [], meta["width"], meta["height"], meta["fps"]
    )
    pick = np.linspace(0, len(frames) - 1, num=min(n_display, len(frames))).astype(int)
    return SetupPreview(
        video_id=video_fingerprint(video_bytes),
        frame_w=meta["width"],
        frame_h=meta["height"],
        fps=meta["fps"],
        frame_count=meta["frame_count"],
        sample_indices=[i for i, _ in frames],
        selection=selection,
        detections=detections,
        display_frames=[frames[int(i)] for i in pick],
    )


# ---------------------------------------------------------------------------
# Review: rim line, validation, overlay
# ---------------------------------------------------------------------------


def rim_line_geometry(
    box: Dict[str, float], manual_rim_zone: Optional[Dict[str, float]] = None
) -> Dict[str, Any]:
    """Rim line (zone top edge) and scoring zone exactly as the outcome rules use them."""
    zone = resolve_rim_scoring_zone(_plain_box(box), manual_rim_zone)
    return {
        "zone": zone,
        "line": {"x1": zone["x1"], "x2": zone["x2"], "y": zone["y1"]},
    }


def validate_hoop_box(box: Dict[str, float], frame_w: int, frame_h: int) -> Optional[str]:
    """Return a human-readable problem with the box, or ``None`` when it is usable."""
    x1, y1, x2, y2 = (float(box[k]) for k in ("x1", "y1", "x2", "y2"))
    if x2 - x1 < MIN_BOX_SIDE_PX or y2 - y1 < MIN_BOX_SIDE_PX:
        return f"hoop box must be at least {MIN_BOX_SIDE_PX}px wide and tall (x2>x1, y2>y1)"
    if x1 < 0 or y1 < 0 or x2 > frame_w or y2 > frame_h:
        return f"hoop box must lie inside the {frame_w}x{frame_h} frame"
    return None


def draw_setup_overlay(
    frame_bgr: np.ndarray,
    box: Optional[Dict[str, float]],
    manual_rim_zone: Optional[Dict[str, float]] = None,
    label: str = "",
) -> np.ndarray:
    """Draw the hoop box, scoring zone and a bold rim line on a copy of the frame."""
    out = frame_bgr.copy()
    if box is None:
        return out
    geo = rim_line_geometry(box, manual_rim_zone)
    x1, y1, x2, y2 = (int(round(box[k])) for k in ("x1", "y1", "x2", "y2"))
    cv2.rectangle(out, (x1, y1), (x2, y2), (255, 140, 0), 2)
    z = geo["zone"]
    cv2.rectangle(out, (int(z["x1"]), int(z["y1"])), (int(z["x2"]), int(z["y2"])), (0, 255, 0), 1)
    ln = geo["line"]
    ly = int(round(ln["y"]))
    # Bold two-tone line so it reads on both bright and dark backgrounds.
    cv2.line(out, (int(ln["x1"]) - 12, ly), (int(ln["x2"]) + 12, ly), (0, 0, 0), 5)
    cv2.line(out, (int(ln["x1"]) - 12, ly), (int(ln["x2"]) + 12, ly), (0, 255, 255), 2)
    text = "rim line" if not label else f"rim line - {label}"
    cv2.putText(out, text, (x1, max(y1 - 8, 14)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1, cv2.LINE_AA)
    return out


# ---------------------------------------------------------------------------
# Lock: bind a confirmation to this video and configuration
# ---------------------------------------------------------------------------


def calibration_source_for(
    box: Dict[str, float], proposal: Optional[Dict[str, float]]
) -> str:
    """``auto_confirmed`` only when the user kept the automatic proposal unchanged."""
    if proposal is None:
        return SOURCE_MANUAL
    same = all(
        abs(float(box[k]) - float(proposal[k])) <= BOX_UNCHANGED_TOLERANCE_PX
        for k in ("x1", "y1", "x2", "y2")
    )
    return SOURCE_AUTO_CONFIRMED if same else SOURCE_MANUAL


def make_locked_calibration(
    video_id: str,
    frame_w: int,
    frame_h: int,
    box: Dict[str, float],
    proposal: Optional[Dict[str, float]],
) -> Dict[str, Any]:
    """Create a lock. Raises ``ValueError`` for an unusable box (nothing is locked)."""
    problem = validate_hoop_box(box, frame_w, frame_h)
    if problem:
        raise ValueError(problem)
    return {
        "video_id": video_id,
        "frame_w": int(frame_w),
        "frame_h": int(frame_h),
        "box": _plain_box(box),
        "source": calibration_source_for(box, proposal),
        "confirmed": True,
    }


def locked_calibration_applies(
    lock: Optional[Dict[str, Any]],
    video_id: Optional[str],
    frame_w: int,
    frame_h: int,
) -> Tuple[bool, Optional[str]]:
    """Whether the lock may be used for this video. The reason is set when it may not."""
    if not lock:
        return False, None
    if not lock.get("confirmed"):
        return False, "hoop calibration was not confirmed by the user"
    if (
        video_id is None
        or lock.get("video_id") != video_id
        or int(lock.get("frame_w", -1)) != int(frame_w)
        or int(lock.get("frame_h", -1)) != int(frame_h)
    ):
        return False, STALE_LOCK_REASON
    if validate_hoop_box(lock["box"], frame_w, frame_h):
        return False, STALE_LOCK_REASON
    return True, None


@dataclass
class LockResolution:
    """What a (possibly stale) lock means for one analysis run."""

    manual_hoop_box: Optional[Dict[str, float]]
    applied: bool
    source: Optional[str]
    stale_reason: Optional[str]

    def status_override(self, status: str, auto_confirmed_status: str) -> str:
        """An unchanged, user-confirmed automatic proposal keeps its own status."""
        if self.applied and self.source == SOURCE_AUTO_CONFIRMED:
            return auto_confirmed_status
        return status


def resolve_locked_calibration(
    lock: Optional[Dict[str, Any]],
    manual_hoop_box: Optional[Dict[str, float]],
    video_id: Optional[str],
    frame_w: int,
    frame_h: int,
) -> LockResolution:
    """Apply a valid lock as the hoop box; ignore a stale one with a stated reason."""
    applies, reason = locked_calibration_applies(lock, video_id, frame_w, frame_h)
    if applies:
        return LockResolution(_plain_box(lock["box"]), True, lock["source"], None)
    return LockResolution(manual_hoop_box, False, None, reason)
