"""
Basketball All Net AI — Streamlit demo for pose-based video analysis.
Run: streamlit run app.py
"""

from __future__ import annotations

import hashlib
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Set

import cv2
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.analysis.ball_tracker import summarize_ball_tracks, track_ball
from src.analysis.form_analyzer import analyze_shot_form, summarize_form_metrics
from src.analysis.hud_state import hud_at_frame
from src.analysis.make_miss_detector import detect_shot_outcomes, summarize_outcomes
from src.analysis.movement_tracker import MovementTracker
from src.analysis.pose_metrics import compute_session_metrics
from src.analysis.shot_detector import ShotDetector, group_shot_candidates
from src.input.video_capture import frames_from_bytes
from src.reporting.plots import plot_movement_path
from src.reporting.shot_review import build_shot_review_table, export_shot_review_clips
from src.reporting.session_report import write_summary_report
from src.storage.calibration_profiles import (
    list_profiles,
    load_calibration_profile,
    save_calibration_profile,
)
from src.storage.session_store import SessionStore
from src.vision.ball_hoop_detector import (
    detect_frame_all,
    load_ball_hoop_detector,
    resolve_session_detection_methods,
    save_ball_hoop_detections,
)
from src.vision.debug_frames import export_shot_debug_frames, export_shot_outcome_debug_images
from src.vision.hoop_selection import (
    CALIBRATION_AUTO_CONFIRMED,
    CALIBRATION_AUTO_REJECTED,
    detections_for_outcome_with_selected_hoop,
    STALE_CONFIRMATION_REASON,
    confirmation_applies,
    hoop_confirmation_block_reason,
    hoop_review_fingerprint,
    evaluate_auto_hoop_selection,
    resolve_hoop_calibration_status,
)
from src.vision.hoop_zones import resolve_rim_scoring_zone
from src.vision.setup_preview import (
    build_setup_preview,
    draw_setup_overlay,
    locked_calibration_applies,
    make_locked_calibration,
    resolve_locked_calibration,
    validate_hoop_box,
    video_fingerprint,
)
from src.vision.overlay_renderer import OverlayRenderer

from src.vision.pose_tracker import PoseTracker, summarize_pose_coverage

# =============================================================================
# Ball / hoop config — edit these constants OR use the Streamlit sidebar
# =============================================================================
# Manual hoop box in pixel coordinates (x1,y1 = top-left, x2,y2 = bottom-right).
# Tune using debug_frame_shot_*.jpg exports after a run.
# Set USE_MANUAL_HOOP_BOX = True and fill coordinates for your footage.
USE_MANUAL_HOOP_BOX = False
MANUAL_HOOP_X1 = 805
MANUAL_HOOP_Y1 = 185
MANUAL_HOOP_X2 = 925
MANUAL_HOOP_Y2 = 285

# Optional manual rim/scoring zone (tighter than hoop box; used for make/miss)
USE_MANUAL_RIM_ZONE = False
MANUAL_RIM_X1 = 445
MANUAL_RIM_Y1 = 92
MANUAL_RIM_X2 = 500
MANUAL_RIM_Y2 = 140

# Legacy dict form (overridden by sidebar / constants above when enabled)
MANUAL_HOOP_BOX: Optional[Dict[str, float]] = None
# Example when USE_MANUAL_HOOP_BOX = True:
# MANUAL_HOOP_BOX = {"x1": 805, "y1": 185, "x2": 925, "y2": 285}

DEFAULT_MODEL_PATH = ROOT / "models" / "basketball_yolo.pt"
USE_ORANGE_BALL_FALLBACK = True
USE_AUTO_RIM_FALLBACK = True
USE_BACKBOARD_FALLBACK = False
SHOW_DEBUG_OVERLAYS_DEFAULT = False
SHOT_WINDOW_PRE_SEC = 0.5
SHOT_WINDOW_POST_SEC = 2.0


def resolve_manual_hoop_box(
    use_manual: bool,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    constant_box: Optional[Dict[str, float]] = None,
) -> Optional[Dict[str, float]]:
    """Build manual hoop dict when enabled; prefer explicit constant_box if set."""
    if constant_box is not None:
        return dict(constant_box)
    if not use_manual:
        return None
    if x2 <= x1 or y2 <= y1:
        return None
    return {"x1": float(x1), "y1": float(y1), "x2": float(x2), "y2": float(y2)}


def resolve_manual_rim_zone(
    use_manual: bool,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
) -> Optional[Dict[str, float]]:
    if not use_manual:
        return None
    if x2 <= x1 or y2 <= y1:
        return None
    return {"x1": float(x1), "y1": float(y1), "x2": float(x2), "y2": float(y2)}


def _shoulder_y_from_pose(pose) -> Optional[float]:
    if not pose.detected or not pose.landmarks:
        return None
    vals = []
    for key in ("left_shoulder", "right_shoulder"):
        pt = pose.landmarks.get(key)
        if pt and pt.visibility >= 0.3:
            vals.append(pt.y)
    return float(sum(vals) / len(vals)) if vals else None


def _in_shot_motion_window(
    frame_index: int,
    candidates,
    fps: float,
    pre_sec: float = SHOT_WINDOW_PRE_SEC,
    post_sec: float = SHOT_WINDOW_POST_SEC,
) -> bool:
    if not candidates:
        return False
    pre_f = int(round(pre_sec * fps))
    post_f = int(round(post_sec * fps))
    for cand in candidates:
        if cand.frame_index - pre_f <= frame_index <= cand.frame_index + post_f:
            return True
    return False


def _ball_context_for_frame(
    pose,
    frame_index: int,
    candidates,
    fps: float,
    manual_hoop_box: Optional[Dict[str, float]],
    prev_ball: Optional[Dict[str, float]],
) -> Dict[str, float]:
    ctx: Dict[str, float] = {}
    shoulder_y = _shoulder_y_from_pose(pose)
    if shoulder_y is not None:
        ctx["shoulder_y"] = shoulder_y
    if manual_hoop_box is not None:
        ctx["hoop_box"] = manual_hoop_box
    if prev_ball is not None:
        ctx["prev_ball_cx"] = prev_ball["cx"]
        ctx["prev_ball_cy"] = prev_ball["cy"]
    if _in_shot_motion_window(frame_index, candidates, fps):
        ctx["in_shot_window"] = 1.0
    return ctx


st.set_page_config(
    page_title="Basketball All Net AI",
    page_icon="🏀",
    layout="wide",
)

st.title("Basketball All Net AI")
st.caption(
    "Pose tracking, shot-motion heuristics, and automatic ball/hoop outcome estimates."
)


def process_video(
    frame_iter,
    metadata,
    progress_callback=None,
    max_frames: int | None = None,
    shot_cooldown_sec: float = 1.0,
    yolo_model_path: Optional[str] = None,
    ball_conf_threshold: float = 0.25,
    manual_hoop_box: Optional[Dict[str, float]] = None,
    manual_rim_zone: Optional[Dict[str, float]] = None,
    use_auto_rim_fallback: bool = True,
    show_debug_overlays: bool = False,
    auto_hoop_confirmed: bool = False,
    video_id: Optional[str] = None,
    reviewed_hoop: Optional[Dict[str, object]] = None,
    locked_calibration: Optional[Dict[str, object]] = None,
):
    """Run the full analysis pipeline on a frame iterator."""
    tracker = PoseTracker()
    renderer = OverlayRenderer()
    movement = MovementTracker()
    shots = ShotDetector()

    yolo_detector, yolo_warning = load_ball_hoop_detector(yolo_model_path)

    poses = []
    pose_rows = []
    frames_buffer = []
    ball_hoop_detections: List[Dict] = []
    detections_by_frame: Dict[int, List[Dict]] = {}
    ball_methods_seen: Set[str] = {"none"}
    hoop_methods_seen: Set[str] = {"none"}
    frames_done = 0
    annotated_writer = None
    prev_ball: Optional[Dict[str, float]] = None
    frame_w = int(getattr(metadata, "width", 1280))
    frame_h = int(getattr(metadata, "height", 720))

    # A hoop locked in the setup preview is used only for the video and frame
    # size it was confirmed for. Otherwise it is ignored with an explicit reason
    # and the normal P0 confirmation protections apply.
    lock_res = resolve_locked_calibration(
        locked_calibration, manual_hoop_box, video_id, frame_w, frame_h
    )
    manual_hoop_box = lock_res.manual_hoop_box
    lock_applied, lock_source = lock_res.applied, lock_res.source
    stale_lock_reason = lock_res.stale_reason

    try:
        for frame_index, frame in frame_iter:
            if max_frames is not None and frames_done >= max_frames:
                break

            pose = tracker.process(frame_index, frame)
            poses.append(pose)
            pose_rows.append(pose.to_flat_dict())
            frames_buffer.append((frame_index, frame))

            movement.update(pose)
            shots.update(pose)

            time_sec = frame_index / metadata.fps if metadata.fps > 0 else 0.0
            ball_context = _ball_context_for_frame(
                pose,
                frame_index,
                shots.candidates,
                metadata.fps,
                manual_hoop_box,
                prev_ball,
            )
            frame_dets, bm, hm = detect_frame_all(
                frame,
                frame_index,
                time_sec,
                yolo_detector=yolo_detector,
                conf_threshold=ball_conf_threshold,
                use_orange_fallback=USE_ORANGE_BALL_FALLBACK,
                manual_hoop_box=manual_hoop_box,
                use_auto_rim_fallback=use_auto_rim_fallback,
                use_backboard_fallback=USE_BACKBOARD_FALLBACK,
                ball_context=ball_context,
            )
            ball_methods_seen.add(bm)
            hoop_methods_seen.add(hm)

            if frame_dets:
                ball_hoop_detections.extend(frame_dets)
                detections_by_frame[frame_index] = frame_dets
                for det in frame_dets:
                    if det.get("class_name") == "ball":
                        prev_ball = {"cx": det["cx"], "cy": det["cy"]}
                        break

            frames_done += 1

            if progress_callback and metadata.frame_count > 0:
                progress_callback(min(0.85, frames_done / metadata.frame_count))
            elif progress_callback:
                progress_callback(min(0.85, frames_done / 300))

        movement_summary = movement.summary()
        candidates = shots.candidates
        grouped_attempts = group_shot_candidates(
            candidates, metadata.fps, cooldown_sec=shot_cooldown_sec
        )
        metrics = compute_session_metrics(
            poses,
            movement_summary,
            candidates,
            grouped_attempts,
            metadata.fps,
            shot_cooldown_sec,
        )

        ball_detection_method, hoop_detection_method = resolve_session_detection_methods(
            ball_methods_seen, hoop_methods_seen
        )
        detections_df = pd.DataFrame(ball_hoop_detections)
        pose_df = pd.DataFrame(pose_rows)
        # A manual box is the only confirmed calibration. Without one, an
        # automatic estimate is used only when the detections support a single
        # hoop location; otherwise there is no validated hoop for this session.
        auto_hoop_selection = None
        if manual_hoop_box is None and "auto_rim_fallback" in hoop_detection_method:
            auto_hoop_selection = evaluate_auto_hoop_selection(
                detections_df,
                pose_df,
                grouped_attempts,
                frame_w,
                frame_h,
                metadata.fps,
            )
        resolved_hoop_box = manual_hoop_box or (
            auto_hoop_selection.box if auto_hoop_selection is not None else None
        )
        # A confirmation only counts for the video and hoop the user reviewed.
        hoop_review = hoop_review_fingerprint(
            video_id, hoop_detection_method, resolved_hoop_box
        )
        confirmation_applied = bool(
            auto_hoop_confirmed and confirmation_applies(reviewed_hoop, hoop_review)
        )
        stale_confirmation = bool(auto_hoop_confirmed and not confirmation_applied)
        hoop_calibration_status = resolve_hoop_calibration_status(
            manual_hoop_box,
            hoop_detection_method,
            auto_hoop_selection,
            user_confirmed=confirmation_applied,
        )
        # The user confirmed the automatic proposal itself in the preview.
        hoop_calibration_status = lock_res.status_override(
            hoop_calibration_status, CALIBRATION_AUTO_CONFIRMED
        )
        hoop_unavailable_reason = (
            auto_hoop_selection.reason
            if hoop_calibration_status == CALIBRATION_AUTO_REJECTED
            and auto_hoop_selection is not None
            else hoop_confirmation_block_reason(hoop_calibration_status)
        )
        if stale_lock_reason and hoop_unavailable_reason is not None:
            hoop_unavailable_reason = stale_lock_reason + "; " + hoop_unavailable_reason
        if stale_confirmation and hoop_unavailable_reason is not None:
            hoop_unavailable_reason = STALE_CONFIRMATION_REASON + "; " + hoop_unavailable_reason
        outcomes_enabled = (
            ball_detection_method != "none"
            and hoop_detection_method != "none"
            and hoop_unavailable_reason is None
        )
        outcome_detections_df = detections_for_outcome_with_selected_hoop(
            detections_df,
            resolved_hoop_box,
            grouped_attempts,
            metadata.fps,
            hoop_detection_method,
        )
        ball_tracks_df = track_ball(
            detections_df,
            metadata.fps,
            max_gap_frames=3,
            frame_size=(frame_w, frame_h),
        )
        track_stats = summarize_ball_tracks(ball_tracks_df)
        if hasattr(ball_tracks_df, "attrs") and ball_tracks_df.attrs.get("rejected_ball_jumps"):
            track_stats["rejected_ball_jumps"] = int(
                ball_tracks_df.attrs["rejected_ball_jumps"]
            )
        shots_df = pd.DataFrame([g.to_dict() for g in grouped_attempts])
        outcomes_df = detect_shot_outcomes(
            shots_df,
            ball_tracks_df,
            outcome_detections_df,
            metadata.fps,
            manual_hoop_box=manual_hoop_box,
            hoop_detection_method=hoop_detection_method,
            ball_detection_method=ball_detection_method,
            pose_df=pose_df,
            manual_rim_zone=manual_rim_zone,
            hoop_unavailable_reason=hoop_unavailable_reason,
        )
        outcome_summary = summarize_outcomes(outcomes_df)

        peak_labels = {
            g.peak_frame: f"Estimated Shot #{g.shot_id}" for g in grouped_attempts
        }
        candidate_frames = {c.frame_index for c in candidates}
        peak_frames = set(peak_labels.keys())

        out_video_path = None

        for i, (frame_index, frame) in enumerate(frames_buffer):
            pose = poses[i]
            hud = hud_at_frame(
                frame_index,
                grouped_attempts,
                outcomes_df,
                pose,
                outcomes_enabled=outcomes_enabled,
            )

            label_parts = []
            if frame_index in peak_labels:
                label_parts.append(peak_labels[frame_index])

            secondary = None
            if frame_index in candidate_frames and frame_index not in peak_frames:
                secondary = "Shot motion candidate"

            rim_zone = (
                resolve_rim_scoring_zone(resolved_hoop_box, manual_rim_zone)
                if resolved_hoop_box
                else None
            )
            annotated = renderer.draw(
                frame,
                pose,
                hud=hud,
                label=" | ".join(label_parts) if label_parts else None,
                secondary_label=secondary,
                detections=detections_by_frame.get(frame_index),
                hoop_box=resolved_hoop_box,
                rim_zone=rim_zone,
                show_debug_overlays=show_debug_overlays,
            )

            if annotated_writer is None:
                store_tmp = tempfile.mkdtemp()
                out_video_path = Path(store_tmp) / "annotated_video.mp4"
                fourcc = cv2.VideoWriter_fourcc(*"mp4v")
                h, w = annotated.shape[:2]
                annotated_writer = cv2.VideoWriter(
                    str(out_video_path),
                    fourcc,
                    metadata.fps,
                    (w, h),
                )

            annotated_writer.write(annotated)

        if progress_callback:
            progress_callback(1.0)

        return {
            "poses": poses,
            "pose_rows": pose_rows,
            "movement_summary": movement_summary,
            "shot_candidates": candidates,
            "grouped_attempts": grouped_attempts,
            "metrics": metrics,
            "annotated_video_path": out_video_path,
            "frames_done": frames_done,
            "yolo_warning": yolo_warning,
            "yolo_available": yolo_detector is not None and yolo_detector.available,
            "ball_hoop_detections": ball_hoop_detections,
            "detections_df": detections_df,
            "ball_tracks_df": ball_tracks_df,
            "outcomes_df": outcomes_df,
            "outcome_summary": outcome_summary,
            "ball_detection_method": ball_detection_method,
            "hoop_detection_method": hoop_detection_method,
            "outcomes_enabled": outcomes_enabled,
            "track_stats": track_stats,
            "manual_hoop_box": manual_hoop_box,
            "manual_rim_zone": manual_rim_zone,
            "resolved_hoop_box": resolved_hoop_box,
            "hoop_calibration_status": hoop_calibration_status,
            "hoop_review": hoop_review,
            "stale_hoop_confirmation": stale_confirmation,
            "stale_hoop_lock_reason": stale_lock_reason,
            "hoop_calibration_lock": (
                {
                    "video_id": locked_calibration["video_id"],
                    "source": lock_source,
                    "frame_w": frame_w,
                    "frame_h": frame_h,
                    "box": locked_calibration["box"],
                }
                if lock_applied
                else None
            ),
            "auto_hoop_selection": auto_hoop_selection,
            "frames_buffer": frames_buffer,
            "detections_by_frame": detections_by_frame,
            "debug_frames": [],
        }
    finally:
        tracker.close()
        if annotated_writer is not None:
            annotated_writer.release()


def save_session_results(pipeline_result, metadata, store: SessionStore):
    """Write all session artifacts to disk."""
    movement = pipeline_result["movement_summary"]
    metrics_obj = pipeline_result["metrics"]
    candidates = pipeline_result["shot_candidates"]
    grouped = pipeline_result["grouped_attempts"]
    outcomes_df = pipeline_result["outcomes_df"]
    outcome_summary = pipeline_result["outcome_summary"]

    store.save_pose_keypoints(pipeline_result["pose_rows"])
    store.save_movement_path(movement.to_path_rows())
    store.save_shot_candidates([c.to_dict() for c in candidates])
    store.save_shot_attempts([g.to_dict() for g in grouped])
    save_ball_hoop_detections(
        pipeline_result["ball_hoop_detections"],
        store.path_for("ball_hoop_detections.csv"),
    )
    store.save_ball_tracks(pipeline_result["ball_tracks_df"])
    store.save_shot_outcomes(outcomes_df)

    pose_df = pd.DataFrame(pipeline_result["pose_rows"])
    shots_df = pd.DataFrame([g.to_dict() for g in grouped])
    form_df = analyze_shot_form(pose_df, shots_df, metadata.fps)
    form_summary = summarize_form_metrics(form_df)
    store.save_shot_form_metrics(form_df)

    metrics_dict = metrics_obj.to_dict()
    metrics_dict["form_summary"] = form_summary
    metrics_dict.update(outcome_summary)
    metrics_dict["ball_detection_method"] = pipeline_result["ball_detection_method"]
    metrics_dict["hoop_detection_method"] = pipeline_result["hoop_detection_method"]
    metrics_dict["ball_hoop_detection_note"] = pipeline_result["yolo_warning"]
    track_stats = pipeline_result.get("track_stats") or {}
    metrics_dict.update(track_stats)
    manual_hoop = pipeline_result.get("manual_hoop_box")
    if manual_hoop:
        metrics_dict["manual_hoop_box"] = manual_hoop
    manual_rim = pipeline_result.get("manual_rim_zone")
    if manual_rim:
        metrics_dict["manual_rim_zone"] = manual_rim
    metrics_dict["hoop_calibration_status"] = pipeline_result.get(
        "hoop_calibration_status", "none"
    )
    confirmation_block = hoop_confirmation_block_reason(
        metrics_dict["hoop_calibration_status"]
    )
    if confirmation_block:
        if pipeline_result.get("stale_hoop_confirmation"):
            confirmation_block = STALE_CONFIRMATION_REASON + "; " + confirmation_block
        metrics_dict["hoop_confirmation_note"] = confirmation_block
    metrics_dict["hoop_review"] = pipeline_result.get("hoop_review")
    if pipeline_result.get("hoop_calibration_lock"):
        metrics_dict["hoop_calibration_lock"] = pipeline_result["hoop_calibration_lock"]
    if pipeline_result.get("stale_hoop_lock_reason") and confirmation_block:
        metrics_dict["hoop_confirmation_note"] = (
            pipeline_result["stale_hoop_lock_reason"] + "; " + metrics_dict["hoop_confirmation_note"]
        )
    metrics_dict.update(summarize_pose_coverage(pipeline_result["pose_rows"]))
    auto_selection = pipeline_result.get("auto_hoop_selection")
    if auto_selection is not None:
        metrics_dict["auto_hoop_selection_status"] = auto_selection.status
        metrics_dict["auto_hoop_selection_reason"] = auto_selection.reason
        metrics_dict["auto_hoop_selection_diagnostics"] = auto_selection.diagnostics
    if (
        pipeline_result.get("hoop_detection_method") == "auto_rim_fallback"
        and pipeline_result.get("resolved_hoop_box")
    ):
        auto_hoop = pipeline_result["resolved_hoop_box"]
        metrics_dict["auto_hoop_box"] = {
            key: float(auto_hoop[key])
            for key in ("x1", "y1", "x2", "y2")
            if key in auto_hoop
        }
        for key in ("confidence", "selection_score", "support_count", "raw_hoop_detections"):
            if key in auto_hoop:
                metrics_dict[f"auto_hoop_{key}"] = round(float(auto_hoop[key]), 4)
        metrics_dict["auto_rim_detection_note"] = (
            "Auto rim fallback used a conservative colored-rim heuristic with "
            "session-level cluster selection. The hoop box is an unconfirmed "
            "automatic estimate, not a manual calibration. "
            "Inspect overlays and debug frames before trusting outcomes."
        )
    elif metrics_dict["hoop_calibration_status"] == CALIBRATION_AUTO_REJECTED:
        metrics_dict["auto_rim_detection_note"] = (
            "No validated hoop: the automatic rim estimate was rejected, so all "
            "outcomes are uncertain. Enter a manual hoop box to calibrate."
        )
    metrics_dict["outcome_limitations"] = (
        "Orange HSV ball detection, auto rim fallback, and manual hoop boxes are heuristic. "
        "Outcomes remain estimates; uncertain is preferred over wrong."
    )
    metrics_dict["make_miss_detection_note"] = (
        "Known outcomes are automatic heuristic estimates, not verified ground truth. "
        "Makes/misses require release-linked ball trajectory evidence. "
        "Uncertain is preferred when ball tracking is weak."
    )
    store.save_metrics(metrics_dict)

    plot_movement_path(
        movement.points,
        store.path_for("movement_path.png"),
        frame_size=(metadata.width, metadata.height),
    )

    write_summary_report(
        store.path_for("summary_report.txt"),
        metrics_dict,
        candidates,
        grouped,
        str(store.path),
        form_metrics=form_df,
        form_summary=form_summary,
        shot_outcomes=outcomes_df,
    )

    pipeline_result["form_metrics"] = form_df
    pipeline_result["form_summary"] = form_summary
    pipeline_result["metrics_dict"] = metrics_dict

    src_video = pipeline_result.get("annotated_video_path")
    if src_video and Path(src_video).exists():
        dest = store.path_for("annotated_video.mp4")
        dest.write_bytes(Path(src_video).read_bytes())

    debug_hoop_box = (
        pipeline_result.get("manual_hoop_box")
        or pipeline_result.get("resolved_hoop_box")
    )
    debug_paths = export_shot_debug_frames(
        pipeline_result.get("frames_buffer") or [],
        grouped,
        pipeline_result.get("detections_by_frame") or {},
        store.path,
        manual_hoop_box=debug_hoop_box,
        manual_rim_zone=pipeline_result.get("manual_rim_zone"),
        pose_rows=pd.DataFrame(pipeline_result["pose_rows"]),
        shot_indices=[1, 4, 7] if len(grouped) >= 7 else None,
    )
    outcome_debug_paths = export_shot_outcome_debug_images(
        pipeline_result.get("frames_buffer") or [],
        grouped,
        outcomes_df,
        pipeline_result.get("ball_tracks_df"),
        pipeline_result.get("detections_by_frame") or {},
        store.path,
        manual_hoop_box=debug_hoop_box,
        manual_rim_zone=pipeline_result.get("manual_rim_zone"),
        pose_rows=pd.DataFrame(pipeline_result["pose_rows"]),
    )
    pipeline_result["debug_frames"] = debug_paths
    pipeline_result["outcome_debug_frames"] = outcome_debug_paths
    shot_review_df = build_shot_review_table(
        grouped,
        outcomes_df,
        metadata.fps,
        total_frames=len(pipeline_result.get("frames_buffer") or []),
    )
    store.save_shot_review(shot_review_df)
    shot_review_paths = export_shot_review_clips(
        pipeline_result.get("frames_buffer") or [],
        pipeline_result.get("poses") or [],
        grouped,
        outcomes_df,
        pipeline_result.get("detections_by_frame") or {},
        store.path,
        metadata.fps,
        manual_hoop_box=debug_hoop_box,
        manual_rim_zone=pipeline_result.get("manual_rim_zone"),
    )
    pipeline_result["shot_review_df"] = shot_review_df
    pipeline_result["shot_review_paths"] = shot_review_paths

    return store


# --- Sidebar ---
st.sidebar.header("Input")
source_mode = st.sidebar.radio("Source", ["Upload video", "Webcam snapshot"])
max_frames = st.sidebar.slider(
    "Max frames to process (0 = all)",
    min_value=0,
    max_value=2000,
    value=0,
    step=50,
)
max_frames_val = None if max_frames == 0 else max_frames

shot_cooldown_sec = st.sidebar.slider(
    "Shot grouping cooldown (sec)",
    min_value=0.75,
    max_value=1.25,
    value=0.95,
    step=0.05,
)

st.sidebar.subheader("Ball / hoop detection")
default_model = str(DEFAULT_MODEL_PATH) if DEFAULT_MODEL_PATH.exists() else ""
yolo_model_path = st.sidebar.text_input("YOLO model path (optional)", value=default_model)
yolo_model_path = yolo_model_path.strip() or None
ball_conf_threshold = st.sidebar.slider(
    "Detection confidence threshold",
    min_value=0.2,
    max_value=0.8,
    value=0.25,
    step=0.05,
)
use_auto_rim_fallback = st.sidebar.checkbox(
    "Use automatic rim fallback",
    value=USE_AUTO_RIM_FALLBACK,
)
auto_hoop_confirmed = st.sidebar.checkbox(
    "I reviewed the automatic hoop overlay and confirm it is correct",
    value=False,
    key=f"auto_hoop_confirmed_{st.session_state.get('hoop_confirm_epoch', 0)}",
    help=(
        "Without a manual hoop box, make/miss outcomes stay uncertain until you "
        "confirm the automatic hoop. Run once, check the overlay, then tick this "
        "and run again."
    ),
)
st.sidebar.subheader("Manual hoop box")
use_manual_hoop_sidebar = st.sidebar.checkbox(
    "Use manual hoop box",
    value=USE_MANUAL_HOOP_BOX or MANUAL_HOOP_BOX is not None,
)
if "hoop_x1" not in st.session_state:
    st.session_state.hoop_x1 = int(MANUAL_HOOP_X1)
    st.session_state.hoop_y1 = int(MANUAL_HOOP_Y1)
    st.session_state.hoop_x2 = int(MANUAL_HOOP_X2)
    st.session_state.hoop_y2 = int(MANUAL_HOOP_Y2)
hoop_x1 = st.sidebar.number_input("Hoop x1", step=1, key="hoop_x1")
hoop_y1 = st.sidebar.number_input("Hoop y1", step=1, key="hoop_y1")
hoop_x2 = st.sidebar.number_input("Hoop x2", step=1, key="hoop_x2")
hoop_y2 = st.sidebar.number_input("Hoop y2", step=1, key="hoop_y2")

st.sidebar.subheader("Rim / scoring zone")
use_manual_rim_sidebar = st.sidebar.checkbox(
    "Use manual rim/scoring zone",
    value=USE_MANUAL_RIM_ZONE,
)
if "rim_x1" not in st.session_state:
    st.session_state.rim_x1 = int(MANUAL_RIM_X1)
    st.session_state.rim_y1 = int(MANUAL_RIM_Y1)
    st.session_state.rim_x2 = int(MANUAL_RIM_X2)
    st.session_state.rim_y2 = int(MANUAL_RIM_Y2)
rim_x1 = st.sidebar.number_input("Rim x1", step=1, key="rim_x1")
rim_y1 = st.sidebar.number_input("Rim y1", step=1, key="rim_y1")
rim_x2 = st.sidebar.number_input("Rim x2", step=1, key="rim_x2")
rim_y2 = st.sidebar.number_input("Rim y2", step=1, key="rim_y2")

st.sidebar.subheader("Calibration profiles")
profile_names = list_profiles()
selected_profile = st.sidebar.selectbox(
    "Load profile",
    options=[""] + profile_names,
    format_func=lambda x: x or "(none)",
)
if st.sidebar.button("Apply profile") and selected_profile:
    prof = load_calibration_profile(selected_profile)
    if prof:
        hb = prof.get("hoop_box", {})
        st.session_state.hoop_x1 = int(hb.get("x1", MANUAL_HOOP_X1))
        st.session_state.hoop_y1 = int(hb.get("y1", MANUAL_HOOP_Y1))
        st.session_state.hoop_x2 = int(hb.get("x2", MANUAL_HOOP_X2))
        st.session_state.hoop_y2 = int(hb.get("y2", MANUAL_HOOP_Y2))
        rz = prof.get("rim_zone")
        if rz:
            st.session_state.rim_x1 = int(rz.get("x1", MANUAL_RIM_X1))
            st.session_state.rim_y1 = int(rz.get("y1", MANUAL_RIM_Y1))
            st.session_state.rim_x2 = int(rz.get("x2", MANUAL_RIM_X2))
            st.session_state.rim_y2 = int(rz.get("y2", MANUAL_RIM_Y2))
        st.sidebar.success(f"Loaded profile: {selected_profile}")
        st.rerun()

new_profile_name = st.sidebar.text_input("Save profile as", value="home_court_cam1")
if st.sidebar.button("Save current calibration"):
    hoop_for_save = resolve_manual_hoop_box(
        use_manual_hoop_sidebar, hoop_x1, hoop_y1, hoop_x2, hoop_y2, MANUAL_HOOP_BOX
    )
    if hoop_for_save and new_profile_name.strip():
        rim_for_save = resolve_manual_rim_zone(
            use_manual_rim_sidebar, rim_x1, rim_y1, rim_x2, rim_y2
        )
        fw = int(st.session_state.get("cal_frame_w", 1280))
        fh = int(st.session_state.get("cal_frame_h", 720))
        path = save_calibration_profile(
            new_profile_name.strip(),
            fw,
            fh,
            hoop_for_save,
            rim_zone=rim_for_save,
        )
        st.sidebar.success(f"Saved {path.name}")
    else:
        st.sidebar.warning("Enable manual hoop box and enter a profile name.")

show_debug_overlays = st.sidebar.checkbox(
    "Show debug overlays",
    value=SHOW_DEBUG_OVERLAYS_DEFAULT,
)
active_manual_hoop = resolve_manual_hoop_box(
    use_manual_hoop_sidebar,
    hoop_x1,
    hoop_y1,
    hoop_x2,
    hoop_y2,
    constant_box=MANUAL_HOOP_BOX,
)
active_manual_rim = resolve_manual_rim_zone(
    use_manual_rim_sidebar, rim_x1, rim_y1, rim_x2, rim_y2
)
if active_manual_hoop:
    st.sidebar.success(
        f"Manual hoop: ({active_manual_hoop['x1']:.0f},{active_manual_hoop['y1']:.0f})"
        f"–({active_manual_hoop['x2']:.0f},{active_manual_hoop['y2']:.0f})"
    )
    if active_manual_rim:
        st.sidebar.success(
            f"Manual rim: ({active_manual_rim['x1']:.0f},{active_manual_rim['y1']:.0f})"
            f"–({active_manual_rim['x2']:.0f},{active_manual_rim['y2']:.0f})"
        )
    else:
        derived = resolve_rim_scoring_zone(active_manual_hoop)
        if derived:
            st.sidebar.caption(
                f"Derived rim: ({derived['x1']:.0f},{derived['y1']:.0f})"
                f"–({derived['x2']:.0f},{derived['y2']:.0f})"
            )
else:
    if use_auto_rim_fallback:
        st.sidebar.info("Manual hoop off; automatic rim fallback will be attempted.")
    else:
        st.sidebar.info("No manual hoop box; outcomes need YOLO hoop or sidebar config.")

uploaded = None
if source_mode == "Upload video":
    uploaded = st.sidebar.file_uploader(
        "Training video",
        type=["mp4", "avi", "mov", "mkv"],
    )
else:
    use_cam = st.sidebar.checkbox("Capture from webcam now")
    if use_cam:
        cam = cv2.VideoCapture(0)
        if cam.isOpened():
            ret, frame = cam.read()
            cam.release()
            if ret:
                st.sidebar.image(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), caption="Webcam")
                if st.sidebar.button("Process webcam frame"):
                    st.session_state["webcam_frame"] = frame

def _render_setup_preview(uploaded_file, manual_rim_zone) -> None:
    """Sample frames, propose a hoop, let the user adjust it, and lock it to this video."""
    video_bytes = uploaded_file.getvalue()
    vid = video_fingerprint(video_bytes)
    with st.expander("Setup preview: review the hoop before the full analysis", expanded=True):
        st.caption(
            "Samples frames from this video (no full run needed), proposes the hoop, and "
            "shows the rim line the made-basket rules use. Adjust the box if needed, "
            "then confirm to lock it to this video."
        )
        pv = st.session_state.get("setup_preview")
        if pv is not None and pv.video_id != vid:
            pv = None
            st.session_state.pop("setup_preview", None)
        if st.button("Sample frames and propose hoop"):
            with st.spinner("Sampling frames..."):
                pv = build_setup_preview(video_bytes)
            st.session_state["setup_preview"] = pv
            start = pv.starting_box
            for k in ("x1", "y1", "x2", "y2"):
                st.session_state[f"pv_{k}"] = int(round(start[k]))
        if pv is None:
            st.info("Click the button to preview the hoop for this video.")
            return
        if pv.proposed_box is not None:
            st.success("Automatic hoop proposed (an unconfirmed estimate until you confirm it).")
        else:
            st.warning(
                f"No automatic hoop accepted: {pv.selection.reason}. Position the box manually."
            )
        cols = st.columns(4)
        box = {}
        for col, k, hi in zip(cols, ("x1", "y1", "x2", "y2"), (pv.frame_w, pv.frame_h, pv.frame_w, pv.frame_h)):
            box[k] = float(
                col.number_input(f"Hoop {k}", min_value=0, max_value=int(hi), step=1, key=f"pv_{k}")
            )
        problem = validate_hoop_box(box, pv.frame_w, pv.frame_h)
        if problem:
            st.error(problem)
        labels = [f"frame {i} ({i / max(pv.fps, 1e-6):.1f}s)" for i, _ in pv.display_frames]
        choice = st.select_slider("Sample frame", options=labels, value=labels[0]) if len(labels) > 1 else labels[0]
        frame = pv.display_frames[labels.index(choice)][1]
        shown = draw_setup_overlay(frame, None if problem else box, manual_rim_zone)
        st.image(cv2.cvtColor(shown, cv2.COLOR_BGR2RGB), caption="Blue: hoop box. Green: scoring zone. Yellow: rim line.")
        lock = st.session_state.get("locked_calibration")
        if st.button("Confirm hoop and lock to this video", disabled=bool(problem)):
            lock = make_locked_calibration(vid, pv.frame_w, pv.frame_h, box, pv.proposed_box)
            st.session_state["locked_calibration"] = lock
        if lock is not None:
            applies, why = locked_calibration_applies(lock, vid, pv.frame_w, pv.frame_h)
            if applies and any(abs(lock["box"][k] - box[k]) > 0.5 for k in box):
                st.warning("The box differs from the locked hoop. Confirm again to lock the new box.")
            elif applies:
                st.success(f"Hoop locked to this video ({lock['source']}). Run the analysis next.")
            else:
                st.warning(why)
            if st.button("Clear locked hoop"):
                st.session_state.pop("locked_calibration", None)
                st.rerun()


if source_mode == "Upload video" and uploaded is not None:
    _render_setup_preview(uploaded, active_manual_rim)

run = st.sidebar.button("Run analysis", type="primary")

if not run:
    st.markdown(
        """
        ### Pipeline
        1. Pose tracking + persistent HUD  
        2. Grouped estimated shot attempts (pose heuristic)  
        3. Ball detection (YOLO or orange HSV fallback)  
        4. Hoop region (YOLO, automatic rim fallback, or manual box)  
        5. Automatic make/miss/uncertain estimates  

        Upload footage and click **Run analysis**.
        """
    )
    st.stop()

if source_mode == "Upload video" and uploaded is None:
    st.error("Please upload a video file first.")
    st.stop()

progress = st.progress(0.0)
status = st.empty()

try:
    if source_mode == "Upload video":
        video_bytes = uploaded.read()
        current_video_id = hashlib.sha256(video_bytes).hexdigest()
        metadata, frame_iter = frames_from_bytes(video_bytes, max_frames=max_frames_val)
        st.session_state["cal_frame_w"] = metadata.width
        st.session_state["cal_frame_h"] = metadata.height
    elif "webcam_frame" in st.session_state:
        frame = st.session_state["webcam_frame"]
        current_video_id = hashlib.sha256(frame.tobytes()).hexdigest()
        h, w = frame.shape[:2]

        class _Meta:
            width, height, fps, frame_count = w, h, 30.0, 1
            source = "webcam"

        metadata = _Meta()

        def _one_frame():
            yield 0, frame

        frame_iter = _one_frame()
    else:
        st.error("Upload a video or capture a webcam frame.")
        st.stop()

    result = process_video(
        frame_iter,
        metadata,
        progress_callback=progress.progress,
        max_frames=max_frames_val,
        shot_cooldown_sec=shot_cooldown_sec,
        yolo_model_path=yolo_model_path,
        ball_conf_threshold=ball_conf_threshold,
        manual_hoop_box=active_manual_hoop,
        manual_rim_zone=active_manual_rim,
        use_auto_rim_fallback=use_auto_rim_fallback,
        show_debug_overlays=show_debug_overlays,
        auto_hoop_confirmed=auto_hoop_confirmed,
        video_id=current_video_id,
        locked_calibration=st.session_state.get("locked_calibration"),
        reviewed_hoop=st.session_state.get("reviewed_hoop"),
    )
    # Remember which video + hoop the user just saw; a later confirmation
    # applies only to that pair. A stale tick is cleared by changing the
    # checkbox key so a fresh, deliberate confirmation is required.
    if result.get("hoop_review") is not None:
        st.session_state["reviewed_hoop"] = result["hoop_review"]
    if result.get("stale_hoop_confirmation"):
        st.session_state["hoop_confirm_epoch"] = st.session_state.get("hoop_confirm_epoch", 0) + 1

    store = SessionStore(base_dir=ROOT / "sessions")
    save_session_results(result, metadata, store)
    progress.progress(1.0)
    status.success(f"Done — outputs saved to `{store.path}`")

    metrics = result["metrics_dict"]
    form_summary = result.get("form_summary") or {}
    form_df = result.get("form_metrics")
    outcomes_df = result.get("outcomes_df")
    shot_review_df = result.get("shot_review_df")
    shot_review_paths = result.get("shot_review_paths") or []

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Frames", metrics["frames_processed"])
    col2.metric("Pose rate", f"{metrics['pose_detection_rate']:.0%}")
    col3.metric("Est. attempts", metrics["estimated_shot_attempts"])
    col4.metric("Raw candidates", metrics["raw_shot_candidates"])

    o1, o2, o3, o4 = st.columns(4)
    if result["outcomes_enabled"]:
        o1.metric("Est. makes", metrics.get("estimated_makes", 0))
        o2.metric("Est. misses", metrics.get("estimated_misses", 0))
        o3.metric("Uncertain", metrics.get("uncertain_outcomes", 0))
        fg = metrics.get("estimated_fg_percent")
        o4.metric("Est. FG%", f"{fg:.1f}%" if fg is not None else "N/A")
    else:
        o1.metric("Est. makes", "N/A")
        o2.metric("Est. misses", "N/A")
        o3.metric("Uncertain", metrics.get("uncertain_outcomes", 0))
        o4.metric("Est. FG%", "N/A")

    if metrics.get("hoop_confirmation_note"):
        st.warning(
            "Outcomes are uncertain: " + str(metrics["hoop_confirmation_note"]) + "."
        )
    if metrics.get("hoop_calibration_status") == CALIBRATION_AUTO_REJECTED:
        st.warning(
            "No validated hoop: "
            f"{metrics.get('auto_hoop_selection_reason')}. "
            "All outcomes are uncertain. Enable the manual hoop box to calibrate."
        )
    st.caption(
        f"Ball: **{metrics.get('ball_detection_method')}** · "
        f"Hoop: **{metrics.get('hoop_detection_method')}** "
        f"({metrics.get('hoop_calibration_status')}) · "
        f"Cooldown **{metrics['shot_cooldown_sec']}s**. "
        "Automatic estimates — not ground truth."
    )

    if form_summary.get("shots_analyzed", 0) > 0:
        st.subheader("Form feedback (pose-based heuristic)")
        f1, f2, f3, f4 = st.columns(4)
        avg_conf = form_summary.get("avg_form_confidence")
        f1.metric("Avg form confidence", f"{avg_conf:.2f}" if avg_conf else "—")
        f2.metric("High-release", form_summary.get("high_release_count", 0))
        f3.metric("Limited knee load", form_summary.get("limited_knee_loading_count", 0))
        avg_ft = form_summary.get("avg_follow_through_sec")
        f4.metric("Avg follow-through", f"{avg_ft:.2f}s" if avg_ft else "—")

    if form_df is not None and not form_df.empty:
        st.subheader("Per-shot form metrics")
        st.dataframe(form_df, use_container_width=True, hide_index=True)

    if outcomes_df is not None and not outcomes_df.empty:
        st.subheader("Shot outcomes (automatic estimates)")
        st.dataframe(outcomes_df, use_container_width=True, hide_index=True)

    if shot_review_df is not None and not shot_review_df.empty:
        st.subheader("Shot review clips")
        review_options = {
            f"Shot #{int(row.shot_id)} ({row.estimated_outcome or 'pending'})": int(row.shot_id)
            for row in shot_review_df.itertuples()
        }
        selected_review = st.selectbox(
            "Review a detected shot",
            options=list(review_options.keys()),
        )
        selected_shot_id = review_options[selected_review]
        selected_row = shot_review_df.loc[
            shot_review_df["shot_id"] == selected_shot_id
        ]
        if not selected_row.empty:
            st.dataframe(selected_row, use_container_width=True, hide_index=True)
        selected_clip = next(
            (
                path
                for path in shot_review_paths
                if Path(path).stem == f"shot_{selected_shot_id:03d}"
            ),
            None,
        )
        if selected_clip and Path(selected_clip).exists():
            st.video(str(selected_clip))

    if result.get("outcome_debug_frames"):
        st.subheader("Per-shot outcome debug")
        ocols = st.columns(min(4, len(result["outcome_debug_frames"])))
        for col, dbg_path in zip(ocols, result["outcome_debug_frames"][:4]):
            if Path(dbg_path).exists():
                col.image(str(dbg_path), caption=Path(dbg_path).name)

    if result.get("debug_frames"):
        st.subheader("Debug frames (hoop tuning)")
        dbg_cols = st.columns(min(3, len(result["debug_frames"])))
        for col, dbg_path in zip(dbg_cols, result["debug_frames"]):
            if Path(dbg_path).exists():
                col.image(str(dbg_path), caption=Path(dbg_path).name)

    st.subheader("Annotated video")
    vid_path = store.path_for("annotated_video.mp4")
    if vid_path.exists():
        st.video(str(vid_path))

    st.subheader("Movement path")
    plot_path = store.path_for("movement_path.png")
    if plot_path.exists():
        st.image(str(plot_path))

    st.subheader("Summary report")
    report_path = store.path_for("summary_report.txt")
    if report_path.exists():
        st.text(report_path.read_text(encoding="utf-8"))

    with st.expander("Metrics (JSON)"):
        st.json(metrics)

    st.subheader("Downloads")
    for name in (
        "pose_keypoints.csv",
        "movement_path.csv",
        "shot_candidates.csv",
        "shot_attempts.csv",
        "shot_form_metrics.csv",
        "ball_hoop_detections.csv",
        "ball_tracks.csv",
        "shot_outcomes.csv",
        "shot_review.csv",
        "debug_frame_shot_001.jpg",
        "debug_frame_shot_004.jpg",
        "debug_frame_shot_007.jpg",
        "metrics.json",
        "summary_report.txt",
    ):
        fp = store.path_for(name)
        if fp.exists():
            st.download_button(f"Download {name}", fp.read_bytes(), file_name=name)
    if shot_review_paths:
        for clip_path in shot_review_paths:
            clip_path = Path(clip_path)
            if clip_path.exists():
                st.download_button(
                    f"Download {clip_path.name}",
                    clip_path.read_bytes(),
                    file_name=clip_path.name,
                )

except ValueError as e:
    st.error(f"Video error: {e}")
    st.exception(e)
except Exception as e:
    st.exception(e)
