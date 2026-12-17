"""
Basketball All Net AI — Streamlit demo for pose-based video analysis.
Run: streamlit run app.py
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path
from typing import Dict, Optional

import cv2
import streamlit as st

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.input.video_capture import frames_from_bytes
from src.pipeline.run import (
    process_video,
    resolve_manual_hoop_box,
    resolve_manual_rim_zone,
    save_session_results,
)
from src.storage.calibration_profiles import (
    list_profiles,
    load_calibration_profile,
    save_calibration_profile,
)
from src.storage.session_store import SessionStore
from src.vision.hoop_selection import CALIBRATION_AUTO_REJECTED
from src.vision.hoop_zones import resolve_rim_scoring_zone
from src.vision.setup_preview import (
    build_setup_preview,
    draw_setup_overlay,
    locked_calibration_applies,
    make_locked_calibration,
    validate_hoop_box,
    video_fingerprint,
)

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

RFDETR_MODEL_PATH = ROOT / "models" / "rfdetr_ball_rim.onnx"
YOLO_MODEL_PATH = ROOT / "models" / "basketball_yolo.pt"
DEFAULT_MODEL_PATH = RFDETR_MODEL_PATH if RFDETR_MODEL_PATH.exists() else YOLO_MODEL_PATH
USE_ORANGE_BALL_FALLBACK = True
USE_AUTO_RIM_FALLBACK = True
USE_BACKBOARD_FALLBACK = False
SHOW_DEBUG_OVERLAYS_DEFAULT = False


st.set_page_config(
    page_title="Basketball All Net AI",
    page_icon="🏀",
    layout="wide",
)

st.title("Basketball All Net AI")
st.caption(
    "Pose tracking, shot-motion heuristics, and automatic ball/hoop outcome estimates."
)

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
yolo_model_path = st.sidebar.text_input(
    "Detector model path (optional: .onnx = RF-DETR, .pt = YOLO)", value=default_model
)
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
        st.sidebar.info("No manual hoop box; outcomes need a detector hoop or sidebar config.")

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
        3. Ball detection (RF-DETR / YOLO model, or orange HSV fallback)  
        4. Hoop region (model, automatic rim fallback, or manual box)  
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
        reopen_frames = lambda: frames_from_bytes(  # noqa: E731
            video_bytes, max_frames=max_frames_val
        )[1]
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
        reopen_frames = None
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
        use_orange_ball_fallback=USE_ORANGE_BALL_FALLBACK,
        use_backboard_fallback=USE_BACKBOARD_FALLBACK,
        reopen_frames=reopen_frames,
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
