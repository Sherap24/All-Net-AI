"""Full video analysis pipeline without any Streamlit dependency.

``process_video`` and ``save_session_results`` were moved here unchanged from
``app.py`` so the same analysis can run from the Streamlit app, from
``scripts/run_pipeline.py``, or from a future backend worker.
"""

from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple

import cv2
import pandas as pd

from src.analysis.ball_first import resolve_shot_attempts
from src.analysis.ball_tracker import summarize_ball_tracks, track_ball
from src.analysis.form_analyzer import analyze_shot_form, summarize_form_metrics
from src.analysis.hud_state import hud_at_frame
from src.analysis.make_miss_detector import detect_shot_outcomes, summarize_outcomes
from src.analysis.movement_tracker import MovementTracker
from src.analysis.pose_metrics import compute_session_metrics
from src.analysis.shot_detector import ShotDetector, group_shot_candidates
from src.reporting.plots import plot_movement_path
from src.reporting.shot_review import build_shot_review_table, export_shot_review_clips
from src.reporting.session_report import write_summary_report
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
    several_hoops_in_view,
)
from src.vision.hoop_zones import PIPELINE_HOOP_BOX_KIND, resolve_rim_scoring_zone
from src.vision.setup_preview import resolve_locked_calibration
from src.vision.overlay_renderer import OverlayRenderer

from src.vision.pose_tracker import PoseTracker, summarize_pose_coverage
from src.pipeline.frame_store import RetainedFrames, retained_frame_indices, total_frames_of

ROOT = Path(__file__).resolve().parents[2]
RFDETR_MODEL_PATH = ROOT / "models" / "rfdetr_ball_rim.onnx"
YOLO_MODEL_PATH = ROOT / "models" / "basketball_yolo.pt"
# Prefer the Apache-2.0 RF-DETR detector; YOLO (AGPL) only as a local research fallback.
DEFAULT_MODEL_PATH = RFDETR_MODEL_PATH if RFDETR_MODEL_PATH.exists() else YOLO_MODEL_PATH
USE_ORANGE_BALL_FALLBACK = True
USE_AUTO_RIM_FALLBACK = True
USE_BACKBOARD_FALLBACK = False
SHOT_WINDOW_PRE_SEC = 0.5
SHOT_WINDOW_POST_SEC = 2.0
DEFAULT_SHOT_COOLDOWN_SEC = 0.95
DEFAULT_BALL_CONF_THRESHOLD = 0.25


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


def process_video(
    frame_iter,
    metadata,
    progress_callback: Optional[Callable[[float], None]] = None,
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
    use_orange_ball_fallback: bool = USE_ORANGE_BALL_FALLBACK,
    use_backboard_fallback: bool = USE_BACKBOARD_FALLBACK,
    reopen_frames: Optional[Callable[[], Iterable[Tuple[int, object]]]] = None,
    work_dir: Optional[Path] = None,
):
    """Run the full analysis pipeline on a frame iterator.

    When ``reopen_frames`` is given it must return a fresh iterator over the
    same frames. The pipeline then does not keep decoded frames in memory: it
    decodes the video a second time to render the annotated video and keeps
    only the frames the per-shot exports need (``RetainedFrames``). Without it,
    every frame is buffered as before (used for the single webcam frame).

    The annotated video is first written to a new folder under ``work_dir`` (the
    system temp folder by default). The caller removes it.
    """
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
            if reopen_frames is None:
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
                use_orange_fallback=use_orange_ball_fallback,
                manual_hoop_box=manual_hoop_box,
                use_auto_rim_fallback=use_auto_rim_fallback,
                use_backboard_fallback=use_backboard_fallback,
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
        # Pose attempts guide the automatic hoop choice; the final attempts are
        # decided below, once the hoop and the ball track are known.
        pose_attempts = group_shot_candidates(
            candidates, metadata.fps, cooldown_sec=shot_cooldown_sec
        )

        ball_detection_method, hoop_detection_method = resolve_session_detection_methods(
            ball_methods_seen, hoop_methods_seen
        )
        detections_df = pd.DataFrame(ball_hoop_detections)
        pose_df = pd.DataFrame(pose_rows)
        # A manual box is the only confirmed calibration. Without one, an
        # automatic estimate is used only when the detections support a single
        # hoop location; otherwise there is no validated hoop for this session.
        # The same choice is needed when the model sees several hoops at once:
        # their boxes must never be mixed into one.
        auto_hoop_selection = None
        if manual_hoop_box is None and (
            "auto_rim_fallback" in hoop_detection_method
            or several_hoops_in_view(detections_df, frame_w, metadata.fps)
        ):
            auto_hoop_selection = evaluate_auto_hoop_selection(
                detections_df,
                pose_df,
                pose_attempts,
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
        # Only a rim the outcomes may use can decide what counts as a shot.
        confirmed_rim = (
            resolve_rim_scoring_zone(resolved_hoop_box, manual_rim_zone, PIPELINE_HOOP_BOX_KIND)
            if outcomes_enabled
            else None
        )
        grouped_attempts, attempt_note = resolve_shot_attempts(
            pose_attempts,
            ball_tracks_df,
            detections_df,
            confirmed_rim,
            metadata.fps,
            frames_done,
            ball_detection_method,
            pose_df=pose_df,
            candidates=candidates,
        )
        metrics = compute_session_metrics(
            poses,
            movement_summary,
            candidates,
            grouped_attempts,
            metadata.fps,
            shot_cooldown_sec,
        )
        metrics.shot_detection_note = attempt_note
        outcome_detections_df = detections_for_outcome_with_selected_hoop(
            detections_df,
            resolved_hoop_box,
            grouped_attempts,
            metadata.fps,
            hoop_detection_method,
            session_hoop_only=auto_hoop_selection is not None,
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
            hoop_box_kind=PIPELINE_HOOP_BOX_KIND,
        )
        outcome_summary = summarize_outcomes(outcomes_df)

        peak_labels = {
            g.peak_frame: f"Estimated Shot #{g.shot_id}" for g in grouped_attempts
        }
        candidate_frames = {c.frame_index for c in candidates}
        peak_frames = set(peak_labels.keys())

        out_video_path = None

        keep_indices = retained_frame_indices(
            grouped_attempts, outcomes_df, metadata.fps, frames_done
        )
        retained = RetainedFrames(total_frames=frames_done)
        poses_by_index = {p.frame_index: p for p in poses}
        render_source = frames_buffer if reopen_frames is None else reopen_frames()

        for i, (frame_index, frame) in enumerate(render_source):
            if i >= frames_done:
                break
            pose = poses_by_index.get(frame_index)
            if pose is None:
                raise RuntimeError(
                    f"render pass frame {frame_index} was not seen in the analysis pass; "
                    "reopen_frames must yield the same frames"
                )
            if reopen_frames is not None and frame_index in keep_indices:
                retained.add(frame_index, frame)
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
                resolve_rim_scoring_zone(
                    resolved_hoop_box, manual_rim_zone, PIPELINE_HOOP_BOX_KIND
                )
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
                store_tmp = tempfile.mkdtemp(dir=work_dir)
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

        close = getattr(render_source, "close", None)
        if reopen_frames is not None and callable(close):
            close()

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
            # Legacy path: every frame as (index, frame) pairs. Streaming path:
            # only the frames the per-shot exports use, JPEG-compressed.
            "frames_buffer": frames_buffer if reopen_frames is None else retained,
            "total_frames": frames_done,
            "detections_by_frame": detections_by_frame,
            "debug_frames": [],
        }
    finally:
        tracker.close()
        if annotated_writer is not None:
            annotated_writer.release()


def _total_frames(pipeline_result) -> int:
    total = pipeline_result.get("total_frames")
    if total is not None:
        return int(total)
    return total_frames_of(pipeline_result.get("frames_buffer"))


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
        total_frames=_total_frames(pipeline_result),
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
        total_frames=_total_frames(pipeline_result),
    )
    pipeline_result["shot_review_df"] = shot_review_df
    pipeline_result["shot_review_paths"] = shot_review_paths

    return store


def run_video_file(
    video_path: Path,
    out_dir: Path,
    max_frames: Optional[int] = None,
    manual_hoop_box: Optional[Dict[str, float]] = None,
    manual_rim_zone: Optional[Dict[str, float]] = None,
    shot_cooldown_sec: float = DEFAULT_SHOT_COOLDOWN_SEC,
    yolo_model_path: Optional[str] = None,
    ball_conf_threshold: float = DEFAULT_BALL_CONF_THRESHOLD,
    use_auto_rim_fallback: bool = USE_AUTO_RIM_FALLBACK,
    progress_callback: Optional[Callable[[float], None]] = None,
):
    """Analyze a video file the way the Streamlit upload path does.

    Defaults mirror the Streamlit sidebar defaults. Without a manual hoop box,
    an automatic hoop is never user-confirmed here, so outcomes stay uncertain
    unless the hoop is supplied explicitly.

    Returns ``(store, pipeline_result, metadata)``.
    """
    from src.input.video_capture import frames_from_bytes

    video_bytes = Path(video_path).read_bytes()
    video_id = hashlib.sha256(video_bytes).hexdigest()
    metadata, frame_iter = frames_from_bytes(video_bytes, max_frames=max_frames)

    def reopen():
        return frames_from_bytes(video_bytes, max_frames=max_frames)[1]

    result = process_video(
        frame_iter,
        metadata,
        progress_callback=progress_callback,
        max_frames=max_frames,
        shot_cooldown_sec=shot_cooldown_sec,
        yolo_model_path=yolo_model_path,
        ball_conf_threshold=ball_conf_threshold,
        manual_hoop_box=manual_hoop_box,
        manual_rim_zone=manual_rim_zone,
        use_auto_rim_fallback=use_auto_rim_fallback,
        show_debug_overlays=False,
        auto_hoop_confirmed=False,
        video_id=video_id,
        reviewed_hoop=None,
        locked_calibration=None,
        reopen_frames=reopen,
    )
    store = SessionStore(base_dir=Path(out_dir))
    save_session_results(result, metadata, store)
    return store, result, metadata
