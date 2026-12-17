"""Shot-attempt labeling page (ground truth for evaluation).

Run:  .\\.venv\\Scripts\\streamlit.exe run scripts\\label_app.py

Scrub a video frame by frame, mark the release and rim-crossing frames, set the
outcome and context, and save rows to labels/<session_id>/attempts.csv.
Blind by default: pipeline predictions are hidden unless "Show pipeline output"
is ticked, and labels saved while it is ticked are tagged in their notes.
"""

from __future__ import annotations

import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import cv2
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.eval.frames import check_seek_consistency, read_frame, video_info  # noqa: E402
from src.eval.labels import (  # noqa: E402
    CAMERA_POSITIONS,
    LABEL_COLUMNS,
    OUTCOME_LABELS,
    ORIENTATIONS,
    SHOT_TYPES,
    SPLIT_NAMES,
    LabelValidationError,
    assign_split,
    attempts_path,
    empty_labels_frame,
    load_attempt_labels,
    load_session_meta,
    load_splits,
    new_session_meta,
    next_attempt_id,
    save_attempt_labels,
    save_session_meta,
    save_splits,
    sha256_file,
    split_of,
    validate_session_id,
)
from src.eval.match import load_predictions  # noqa: E402

VIDEO_EXTS = (".mp4", ".mov", ".avi", ".mkv", ".m4v")
VIDEO_SEARCH_DIRS = (ROOT / "videos", ROOT / "data", ROOT / "Not required")
DEFAULT_LABELS_ROOT = ROOT / "labels"
UNBLINDED_TAG = "[pipeline output shown]"
TYPE_PATH = "(type a path below)"
NET_CHOICES = ("unknown", "yes", "no")
ATTEMPT_CHOICES = ("yes - shot attempt", "no - not an attempt")

st.set_page_config(page_title="Label shots - Basketball All Net AI", page_icon="🏀", layout="wide")


# --------------------------------------------------------------------------
# Cached helpers
# --------------------------------------------------------------------------

def _file_key(path: Path):
    stat = path.stat()
    return str(path.resolve()), stat.st_size, stat.st_mtime


@st.cache_data(show_spinner="Hashing video (sha256)...")
def cached_sha256(path: str, size: int, mtime: float) -> str:
    return sha256_file(Path(path))


@st.cache_data(show_spinner=False)
def cached_info(path: str, size: int, mtime: float):
    return video_info(Path(path))


@st.cache_data(show_spinner="Checking frame seeking...")
def cached_seek_check(path: str, size: int, mtime: float, frame_count: int) -> List[int]:
    last = max(0, min(frame_count - 1, 599))
    return check_seek_consistency(Path(path), [0, 1, last // 4, last // 2, last])


@st.cache_resource(show_spinner=False)
def open_capture(path: str, size: int, mtime: float):
    return cv2.VideoCapture(path)


def discover_videos() -> List[Path]:
    found: List[Path] = []
    for folder in VIDEO_SEARCH_DIRS:
        if folder.is_dir():
            found.extend(p for p in sorted(folder.iterdir()) if p.suffix.lower() in VIDEO_EXTS)
    return found


def default_session_id(video: Path) -> str:
    sid = re.sub(r"[^A-Za-z0-9_\-]+", "_", video.stem).strip("_-")
    return sid or "session"


def _rel(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path.resolve())


def _fmt_frame(frame: Optional[float], fps: float) -> str:
    if frame is None or (isinstance(frame, float) and math.isnan(frame)):
        return "not set"
    return f"frame {int(frame)} ({frame / fps:.3f} s)" if fps > 0 else f"frame {int(frame)}"


# --------------------------------------------------------------------------
# State callbacks (all widget-state changes happen here, before rendering)
# --------------------------------------------------------------------------

FORM_DEFAULTS = {
    "f_is_attempt": ATTEMPT_CHOICES[0],
    "f_outcome": OUTCOME_LABELS[0],
    "f_shot_type": "unknown",
    "f_net": "unknown",
    "f_notes": "",
}


def reset_draft() -> None:
    st.session_state["d_release"] = None
    st.session_state["d_rim"] = None
    st.session_state["editing_id"] = None
    for k, v in FORM_DEFAULTS.items():
        st.session_state[k] = v


def set_frame(value: int, max_idx: int) -> None:
    st.session_state["frame_idx"] = int(min(max(value, 0), max_idx))


def mark(field: str, value: Optional[int]) -> None:
    st.session_state[field] = value


def load_for_edit(row: Dict[str, Any], max_idx: int) -> None:
    def _int(v):
        return None if v is None or (isinstance(v, float) and math.isnan(v)) else int(v)

    st.session_state["editing_id"] = int(row["attempt_id"])
    st.session_state["d_release"] = _int(row.get("release_frame"))
    st.session_state["d_rim"] = _int(row.get("rim_cross_frame"))
    st.session_state["f_is_attempt"] = ATTEMPT_CHOICES[0] if int(row["is_attempt"]) == 1 else ATTEMPT_CHOICES[1]
    if row.get("outcome_label") in OUTCOME_LABELS:
        st.session_state["f_outcome"] = row["outcome_label"]
    st.session_state["f_shot_type"] = row.get("shot_type") if row.get("shot_type") in SHOT_TYPES else "unknown"
    net = row.get("net_present")
    st.session_state["f_net"] = "unknown" if net is None or math.isnan(net) else ("yes" if net == 1 else "no")
    if row.get("camera_position") in CAMERA_POSITIONS:
        st.session_state["f_camera"] = row["camera_position"]
    if row.get("orientation") in ORIENTATIONS:
        st.session_state["f_orientation"] = row["orientation"]
    notes = row.get("notes")
    st.session_state["f_notes"] = "" if not isinstance(notes, str) else notes
    anchor = st.session_state["d_release"] if st.session_state["d_release"] is not None else st.session_state["d_rim"]
    if anchor is not None:
        set_frame(anchor, max_idx)


def save_label(ctx: Dict[str, Any]) -> None:
    labels: pd.DataFrame = ctx["labels"]
    ss = st.session_state
    is_attempt = 1 if ss["f_is_attempt"] == ATTEMPT_CHOICES[0] else 0
    notes = (ss.get("f_notes") or "").strip()
    if ss.get("show_pipeline") and UNBLINDED_TAG not in notes:
        notes = (notes + " " + UNBLINDED_TAG).strip()
    editing = ss.get("editing_id")
    row = {
        "attempt_id": editing if editing is not None else next_attempt_id(labels),
        "video_file": ctx["video_file"],
        "video_sha256": ctx["sha"],
        "release_frame": ss.get("d_release"),
        "rim_cross_frame": ss.get("d_rim"),
        "release_time_s": None,
        "rim_cross_time_s": None,
        "is_attempt": is_attempt,
        "outcome_label": ss["f_outcome"] if is_attempt else None,
        "shot_type": ss["f_shot_type"] if is_attempt else None,
        "net_present": {"yes": 1, "no": 0}.get(ss["f_net"]),
        "camera_position": ss.get("f_camera"),
        "orientation": ss.get("f_orientation"),
        "fps": ctx["fps"],
        "labeler": (ss.get("labeler") or "").strip() or None,
        "label_source": "manual_label",
        "notes": notes or None,
    }
    others = labels[labels["attempt_id"] != editing] if editing is not None else labels
    new = pd.concat([others[LABEL_COLUMNS], pd.DataFrame([row], columns=LABEL_COLUMNS)], ignore_index=True)
    try:
        save_attempt_labels(new, ctx["path"])
    except LabelValidationError as exc:
        ss["flash"] = ("error", "Not saved: " + "; ".join(exc.errors))
        return
    _ensure_meta(ctx)
    verb = "Updated" if editing is not None else "Saved"
    ss["flash"] = ("success", f"{verb} attempt #{row['attempt_id']}.")
    reset_draft()


def delete_label(ctx: Dict[str, Any], attempt_id: int) -> None:
    labels: pd.DataFrame = ctx["labels"]
    try:
        save_attempt_labels(labels[labels["attempt_id"] != attempt_id], ctx["path"])
    except LabelValidationError as exc:
        st.session_state["flash"] = ("error", "Not deleted: " + "; ".join(exc.errors))
        return
    st.session_state["flash"] = ("success", f"Deleted attempt #{attempt_id}.")
    if st.session_state.get("editing_id") == attempt_id:
        reset_draft()


def _ensure_meta(ctx: Dict[str, Any]) -> None:
    if load_session_meta(ctx["labels_root"], ctx["sid"]):
        return
    info = ctx["info"]
    meta = new_session_meta(
        ctx["sid"], ctx["video_file"], ctx["sha"], info.fps, info.frame_count, info.width, info.height
    )
    save_session_meta(ctx["labels_root"], ctx["sid"], meta)


def save_pipeline_dir(ctx: Dict[str, Any]) -> None:
    _ensure_meta(ctx)
    meta = load_session_meta(ctx["labels_root"], ctx["sid"])
    value = (st.session_state.get("pipeline_dir_input") or "").strip()
    meta["pipeline_session_dir"] = value or None
    save_session_meta(ctx["labels_root"], ctx["sid"], meta)
    st.session_state["flash"] = ("success", f"pipeline_session_dir set to {value or 'none'}.")


def save_split(ctx: Dict[str, Any]) -> None:
    try:
        splits = assign_split(load_splits(ctx["labels_root"]), ctx["sid"], st.session_state["split_choice"])
        save_splits(ctx["labels_root"], splits)
    except (ValueError, LabelValidationError) as exc:
        st.session_state["flash"] = ("error", f"Split not changed: {exc}")
        return
    st.session_state["flash"] = ("success", f"{ctx['sid']} assigned to {st.session_state['split_choice']}.")


# --------------------------------------------------------------------------
# Page
# --------------------------------------------------------------------------

st.title("Shot labeling (ground truth)")
st.caption(
    "Label every real shot attempt in the video, including ones the pipeline may miss. "
    "Release = last frame the ball touches the hand. Rim crossing = first frame the ball "
    "reaches the rim plane (leave empty if never visible)."
)

st.sidebar.header("Video")
labels_root = Path(st.sidebar.text_input("Labels folder", str(DEFAULT_LABELS_ROOT)))
videos = discover_videos()
choice = st.sidebar.selectbox("Video", [TYPE_PATH] + [_rel(p) for p in videos])
if choice == TYPE_PATH:
    typed = st.sidebar.text_input("Video path").strip().strip('"')
    if not typed:
        st.info(f"Pick a video (searched {', '.join(_rel(d) for d in VIDEO_SEARCH_DIRS)}) or type a path.")
        st.stop()
    video_path = Path(typed)
else:
    video_path = ROOT / choice
if not video_path.is_absolute():
    video_path = ROOT / video_path
if not video_path.is_file():
    st.error(f"Video not found: {video_path}")
    st.stop()

fkey = _file_key(video_path)
info = cached_info(*fkey)
if info.frame_count < 2 or info.fps <= 0:
    st.error(f"Cannot label this file: fps={info.fps}, frames={info.frame_count}.")
    st.stop()
max_idx = info.frame_count - 1

if st.session_state.get("_video_key") != fkey:
    st.session_state["_video_key"] = fkey
    st.session_state["frame_idx"] = 0
    st.session_state["f_orientation"] = info.orientation_guess
    st.session_state.setdefault("f_camera", "side")
    reset_draft()

sid = st.sidebar.text_input("Session id", value=default_session_id(video_path), key=f"sid_{fkey[0]}")
try:
    validate_session_id(sid)
except ValueError as exc:
    st.sidebar.error(str(exc))
    st.stop()
st.sidebar.text_input("Labeler (your name or initials)", key="labeler")

sha = cached_sha256(*fkey)
meta = load_session_meta(labels_root, sid)
if meta.get("video_sha256") and meta["video_sha256"] != sha:
    st.error(f"Session id '{sid}' already belongs to a different video ({meta.get('video_file')}). Pick another id.")
    st.stop()

path = attempts_path(labels_root, sid)
if path.exists():
    try:
        labels = load_attempt_labels(path)
    except LabelValidationError as exc:
        st.error("The existing label file is invalid; fix it before labeling more:")
        for e in exc.errors:
            st.write("- " + e)
        st.stop()
else:
    labels = empty_labels_frame()
if not labels.empty and labels["video_sha256"].notna().any() and labels["video_sha256"].dropna().iloc[0] != sha:
    st.error("This session's attempts.csv was labeled on a different video (sha256 mismatch).")
    st.stop()

ctx = {
    "labels": labels,
    "labels_root": labels_root,
    "sid": sid,
    "path": path,
    "info": info,
    "sha": sha,
    "fps": info.fps,
    "video_file": _rel(video_path),
}

st.sidebar.caption(
    f"{info.width}x{info.height}, {info.fps:.3f} fps, {info.frame_count} frames, sha256 {sha[:12]}..."
)
bad_seek = cached_seek_check(*fkey, info.frame_count)
if bad_seek:
    st.warning(
        f"Frame seeking is not exact for this file (frames {bad_seek} differ from sequential decoding), "
        "so marked frames may not match pipeline frame numbers. Re-encode to constant frame rate first "
        "(see labeling/README_LABELING.txt)."
    )

st.sidebar.header("Evaluation mapping")
st.sidebar.text_input(
    "Pipeline session folder for this video",
    value=meta.get("pipeline_session_dir") or "",
    key="pipeline_dir_input",
    help="e.g. sessions/session_20261220_101500. Stored in meta.json; predictions stay hidden.",
)
st.sidebar.button("Save mapping", on_click=save_pipeline_dir, args=(ctx,))
splits = load_splits(labels_root)
current_split = split_of(splits, sid)
st.sidebar.caption(f"Split: {current_split or 'unassigned'}{' (test split frozen)' if splits.get('frozen') else ''}")
st.sidebar.selectbox("Assign split", SPLIT_NAMES, key="split_choice")
st.sidebar.button("Assign", on_click=save_split, args=(ctx,))
display_width = st.sidebar.slider("Display width (px)", 480, 1920, 960, step=80)

flash = st.session_state.pop("flash", None)
if flash:
    (st.success if flash[0] == "success" else st.error)(flash[1])

# --- Frame scrubber ---------------------------------------------------------
idx = int(st.session_state.get("frame_idx", 0))
step = max(1, int(round(info.fps)))
nav = st.columns(8)
for col, (label, delta) in zip(
    nav, (("-1 s", -step), ("-10", -10), ("-5", -5), ("-1", -1), ("+1", 1), ("+5", 5), ("+10", 10), ("+1 s", step))
):
    col.button(label, on_click=set_frame, args=(idx + delta, max_idx), width="stretch")
st.slider("Frame", 0, max_idx, key="frame_idx")
idx = int(st.session_state["frame_idx"])

frame = read_frame(open_capture(*fkey), idx)
if frame is None:
    st.warning(f"Could not decode frame {idx}.")
else:
    st.image(
        cv2.cvtColor(frame, cv2.COLOR_BGR2RGB),
        caption=f"frame {idx} / {max_idx}   |   t = {idx / info.fps:.3f} s",
        width=display_width,
    )

# --- Draft label ------------------------------------------------------------
editing_id = st.session_state.get("editing_id")
st.subheader(f"Editing attempt #{editing_id}" if editing_id is not None else "New label")
m = st.columns(6)
m[0].button("Mark release here", on_click=mark, args=("d_release", idx), width="stretch")
m[1].button("Mark rim crossing here", on_click=mark, args=("d_rim", idx), width="stretch")
m[2].button("Clear release", on_click=mark, args=("d_release", None), width="stretch")
m[3].button("Clear rim crossing", on_click=mark, args=("d_rim", None), width="stretch")
rel, rim = st.session_state.get("d_release"), st.session_state.get("d_rim")
m[4].button("Go to release", on_click=set_frame, args=(rel or 0, max_idx), disabled=rel is None, width="stretch")
m[5].button("Go to rim crossing", on_click=set_frame, args=(rim or 0, max_idx), disabled=rim is None, width="stretch")
st.write(f"Release: **{_fmt_frame(rel, info.fps)}**  |  Rim crossing: **{_fmt_frame(rim, info.fps)}**")

f = st.columns(3)
f[0].radio("Is this a shot attempt?", ATTEMPT_CHOICES, key="f_is_attempt")
is_attempt = st.session_state["f_is_attempt"] == ATTEMPT_CHOICES[0]
f[0].radio("Net present?", NET_CHOICES, key="f_net", horizontal=True)
f[1].selectbox(
    "Outcome", OUTCOME_LABELS, key="f_outcome", disabled=not is_attempt,
    help="not_determinable = you cannot tell from the video (ball or rim not visible, blur, ...).",
)
f[1].selectbox("Shot type", SHOT_TYPES, key="f_shot_type", disabled=not is_attempt)
f[2].selectbox("Camera position", CAMERA_POSITIONS, key="f_camera")
f[2].selectbox("Orientation", ORIENTATIONS, key="f_orientation")
st.text_input("Notes", key="f_notes")

b = st.columns(3)
b[0].button(
    "Update label" if editing_id is not None else "Save label",
    type="primary", on_click=save_label, args=(ctx,), width="stretch",
)
b[1].button("Discard draft", on_click=reset_draft, width="stretch")

# --- Existing labels ----------------------------------------------------------
st.subheader(f"Saved labels ({len(labels)}) - {_rel(path) if path.exists() else 'none yet'}")
if not labels.empty:
    st.dataframe(labels, width="stretch", hide_index=True)
    ids = [int(i) for i in labels["attempt_id"]]
    e = st.columns(4)
    chosen = e[0].selectbox("Attempt", ids, format_func=lambda i: f"#{i}")
    row = labels[labels["attempt_id"] == chosen].iloc[0].to_dict()
    e[1].button("Load for editing", on_click=load_for_edit, args=(row, max_idx), width="stretch")
    confirm = e[2].checkbox("Confirm delete")
    e[3].button(
        "Delete", on_click=delete_label, args=(ctx, chosen), disabled=not confirm, width="stretch"
    )

# --- Pipeline output (unblinded, opt-in) ------------------------------------
st.divider()
show = st.checkbox(
    "Show pipeline output (breaks blindness; use only for confirming detected attempts)",
    key="show_pipeline",
    value=False,
)
if show:
    st.warning(
        f"Pipeline predictions are visible. Labels saved now are tagged '{UNBLINDED_TAG}' in notes. "
        "Do the attempt-recall pass with this unticked."
    )
    pdir_text = meta.get("pipeline_session_dir") or st.session_state.get("pipeline_dir_input") or ""
    if not pdir_text:
        st.info("Set the pipeline session folder in the sidebar first.")
    else:
        pdir = Path(pdir_text) if Path(pdir_text).is_absolute() else ROOT / pdir_text
        try:
            preds = load_predictions(pdir, fallback_fps=info.fps)
        except (FileNotFoundError, ValueError) as exc:
            st.error(str(exc))
        else:
            if preds.video_id and preds.video_id != sha:
                st.error("That pipeline folder was produced from a different video (sha256 mismatch).")
            st.dataframe(preds.predictions, width="stretch", hide_index=True)
            for w in preds.warnings:
                st.caption(w)
            if not preds.predictions.empty:
                p = st.columns(3)
                shot = p[0].selectbox("Predicted shot", preds.predictions["shot_id"].tolist())
                prow = preds.predictions[preds.predictions["shot_id"] == shot].iloc[0]
                pr, po = prow["pred_release_frame"], prow["pred_rim_frame"]
                p[1].button(
                    "Go to predicted release", on_click=set_frame,
                    args=(0 if pd.isna(pr) else int(pr), max_idx), disabled=pd.isna(pr),
                )
                p[2].button(
                    "Go to predicted rim event", on_click=set_frame,
                    args=(0 if pd.isna(po) else int(po), max_idx), disabled=pd.isna(po),
                )
