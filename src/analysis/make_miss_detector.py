"""Conservative make/miss estimation from ball tracks and hoop detections."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from src.analysis.ball_tracker import BALL_CLASSES
from src.analysis.release_link import ReleaseLinkResult, analyze_release_linkage
from src.utils.scalars import as_bool_flag, as_float
from src.vision.hoop_zones import (
    DEFAULT_SPAN_MODE,
    HOOP_BOX_KIND_HOOP,
    HOOP_BOX_KIND_RIM,
    RIM_ZONE_TOLERANCE_PX,
    SPAN_MODE_LEGACY_PX,
    ball_crosses_scoring_zone,
    hoop_box_with_centers,
    in_zone,
    resolve_rim_scoring_zone,
    scoring_span,
)

HOOP_LIKE_CLASSES = {"hoop", "rim", "basket", "backboard"}
PRE_WINDOW_SEC = 0.5
POST_WINDOW_SEC = 2.0
MIN_HOOP_DETECTIONS = 2
MIN_NON_INTERP_NEAR_HOOP = 4
MIN_DOWNWARD_VY = 1.0
APPROACH_DISTANCE_MULT = 2.2
MANUAL_HOOP_CONFIDENCE = 0.75
RIM_JUMP_WINDOW = 3
MAX_INTERP_RATIO_FOR_OUTCOME = 0.45
# Legacy (fixed-pixel) margin by which the ball must be above the rim-top line
# before it descends through it. Ball-diameter mode uses half a ball diameter.
ENTRY_ABOVE_MARGIN_PX = 8.0
# Longest unobserved stretch allowed between observed points inside a made
# passage (observed above the rim and descending, then observed below it).
# Scaled by fps: round(0.13 s * fps) frames, i.e. 4 at 30 fps and 8 at 60 fps.
MAX_RIM_OCCLUSION_SEC = 0.13
# Time over which "observed descending just before an unobserved gap" is
# measured: 1 frame at 30 fps, 2 frames at 60 fps.
DESCENT_BASELINE_SEC = 0.035
# Largest upward step tolerated between observed points of a made passage.
UPWARD_JITTER_TOLERANCE_PX = 2.0
MIN_BALL_SIZE_SAMPLES = 3
# A net slows the ball. A ball still falling at about full free-fall speed one
# rim width below the rim (a net is about that long) fell in front of or behind
# the net, even when it looks inside the rim's ends from the camera's side.
# 0.9 is the published upper end for balls that went through a net; it is not
# fitted to our shots, where it falls in a wide empty stretch.
MAX_NET_FALL_RATIO = 0.9
# Speed is measured this far either side of that depth: wide enough for
# MIN_NET_FALL_POINTS observations at 30 fps.
NET_FALL_BAND_RIM_WIDTHS = 0.6
MIN_NET_FALL_POINTS = 3
RIM_DIAMETER_M = 0.4572
GRAVITY_M_S2 = 9.81

EVIDENCE_CLEAN = "clean"
EVIDENCE_OCCLUDED = "occluded"

REASON_NO_VALIDATED_HOOP = "uncertain: no validated hoop"

OUTCOME_CSV_COLUMNS = [
    "shot_id",
    "attempt_start_frame",
    "release_frame",
    "attempt_end_frame",
    "search_start_frame",
    "search_end_frame",
    "outcome",
    "outcome_confidence",
    "outcome_frame",
    "make_miss_reason",
    "hoop_x1",
    "hoop_y1",
    "hoop_x2",
    "hoop_y2",
    "rim_x1",
    "rim_y1",
    "rim_x2",
    "rim_y2",
    "ball_track_confidence",
    "hoop_confidence",
    "release_linked_track",
    "valid_points_near_release",
    "valid_points_near_hoop",
    "non_interpolated_points_near_hoop",
    "used_interpolation_for_outcome",
    "release_link_method",
    "distance_first_ball_to_release",
    "distance_first_ball_to_corridor",
    "moving_toward_rim",
    # Additive (Phase 2b). Blank/NaN means "not evaluated", never zero.
    "evidence_level",
    "max_gap_frames",
    "rim_entry_frame",
    "ball_diameter_px",
    "ball_diameter_source",
    "scoring_span_x1",
    "scoring_span_x2",
]


def _empty_outcomes_df() -> pd.DataFrame:
    return pd.DataFrame(columns=OUTCOME_CSV_COLUMNS)


def _stable_hoop_box(hoop_dets: pd.DataFrame) -> Tuple[Optional[Dict[str, float]], float]:
    if hoop_dets.empty:
        return None, 0.0
    box = hoop_box_with_centers(
        {
            "x1": float(hoop_dets["x1"].median()),
            "y1": float(hoop_dets["y1"].median()),
            "x2": float(hoop_dets["x2"].median()),
            "y2": float(hoop_dets["y2"].median()),
        }
    )
    return box, float(hoop_dets["confidence"].mean())


def _hoop_from_manual(manual_box: Dict[str, float]) -> Tuple[Dict[str, float], float]:
    return hoop_box_with_centers(manual_box), MANUAL_HOOP_CONFIDENCE


def _observed_ball_tracks(ball_tracks: pd.DataFrame) -> pd.DataFrame:
    """Observed, accepted detections only (``track_valid == 1``)."""
    if ball_tracks.empty:
        return ball_tracks
    if "track_valid" in ball_tracks.columns:
        return ball_tracks[ball_tracks["track_valid"] == 1].copy()
    return ball_tracks.copy()


def _usable_ball_tracks(ball_tracks: pd.DataFrame) -> pd.DataFrame:
    """
    Observed plus interpolated points, still distinguishable by ``interpolated``.

    Interpolated points are kept so the outcome logic can see when the
    estimated path crosses the rim without observation. Rows that are only a
    rejected detection (not observed, not interpolated) are excluded.
    """
    if ball_tracks.empty:
        return ball_tracks
    keep = pd.Series(True, index=ball_tracks.index)
    if "track_valid" in ball_tracks.columns:
        keep = ball_tracks["track_valid"] == 1
        if "interpolated" in ball_tracks.columns:
            keep = keep | (ball_tracks["interpolated"] == 1)
    return ball_tracks[keep].copy()


def _is_interpolated(row: pd.Series) -> bool:
    if "interpolated" not in row.index:
        return False
    return as_bool_flag(row["interpolated"])


def _release_point(
    pose_df: Optional[pd.DataFrame],
    release_frame: int,
    shooting_side: str,
) -> Optional[Tuple[float, float]]:
    if pose_df is None or pose_df.empty:
        return None
    rows = pose_df[pose_df["frame_index"] == release_frame]
    if rows.empty:
        return None
    row = rows.iloc[0]
    side = shooting_side if shooting_side in ("left", "right") else "right"
    wx = as_float(row.get(f"{side}_wrist_x"))
    wy = as_float(row.get(f"{side}_wrist_y"))
    if wx is None or wy is None:
        for s in ("right", "left"):
            wx = as_float(row.get(f"{s}_wrist_x"))
            wy = as_float(row.get(f"{s}_wrist_y"))
            if wx is not None and wy is not None:
                break
    if wx is None or wy is None:
        return None
    return wx, wy


def _near_rim_zone(cx: float, cy: float, rim_zone: Dict[str, float]) -> bool:
    if in_zone(cx, cy, rim_zone, tolerance=RIM_ZONE_TOLERANCE_PX):
        return True
    dist = float(np.hypot(cx - rim_zone["cx"], cy - rim_zone["cy"]))
    rim_w = rim_zone["x2"] - rim_zone["x1"]
    return dist <= rim_w * APPROACH_DISTANCE_MULT


def _count_hoop_points(post_release: pd.DataFrame, rim_zone: Dict[str, float]) -> Tuple[int, int]:
    valid_near_hoop = 0
    non_interp_near_hoop = 0
    for _, row in post_release.iterrows():
        cx, cy = float(row["cx"]), float(row["cy"])
        if _near_rim_zone(cx, cy, rim_zone):
            valid_near_hoop += 1
            if not _is_interpolated(row):
                non_interp_near_hoop += 1
    return valid_near_hoop, non_interp_near_hoop


def _has_rejected_jump_between(
    ball_tracks: pd.DataFrame,
    first_frame: int,
    last_frame: int,
    window: int = RIM_JUMP_WINDOW,
    ball_dets: Optional[pd.DataFrame] = None,
    rim_zone: Optional[Dict[str, float]] = None,
) -> bool:
    """
    True when a detection was rejected within ``window`` frames of the span.

    With ``ball_dets`` and ``rim_zone``, a rejected frame counts only when one
    of that frame's ball detections is near the rim. A rejected detection far
    from the rim (typically a second ball elsewhere in the picture that
    out-scored the tracked ball) says nothing about what happened at the rim.
    """
    if ball_tracks.empty or "rejected_jump" not in ball_tracks.columns:
        return False
    nearby = ball_tracks[
        (ball_tracks["frame_index"] >= first_frame - window)
        & (ball_tracks["frame_index"] <= last_frame + window)
    ]
    rejected_frames = nearby.loc[nearby["rejected_jump"] == 1, "frame_index"]
    if rejected_frames.empty:
        return False
    if ball_dets is None or rim_zone is None or ball_dets.empty:
        return True
    # The tracker rejects the most confident detection of a frame.
    frames = set(rejected_frames.astype(int))
    frame_dets = ball_dets[ball_dets["frame_index"].isin(frames)]
    top = frame_dets.sort_values("confidence", ascending=False).groupby("frame_index").first()
    if len(top) < len(frames):
        return True  # a rejected frame without its detections: stay conservative
    return any(
        _near_rim_zone(float(cx), float(cy), rim_zone) for cx, cy in zip(top["cx"], top["cy"])
    )


def _frames_contiguous(usable: pd.DataFrame, first_frame: int, last_frame: int) -> bool:
    """True when every frame in [first_frame, last_frame] has a usable point."""
    have = set(
        usable.loc[
            (usable["frame_index"] >= first_frame)
            & (usable["frame_index"] <= last_frame),
            "frame_index",
        ].astype(int)
    )
    return all(fi in have for fi in range(int(first_frame), int(last_frame) + 1))


Obs = Tuple[int, float, float]  # observed point: (frame, cx, cy)


def max_rim_occlusion_frames(fps: float) -> int:
    """Longest unobserved stretch allowed in a made passage, scaled by fps."""
    return max(0, int(round(MAX_RIM_OCCLUSION_SEC * float(fps))))


@dataclass(frozen=True)
class _RimGeometry:
    """Rim lines and horizontal bounds shared by every rule of one attempt."""

    zone: Dict[str, float]
    span: Dict[str, Any]
    legacy: bool
    top: float
    bottom: float
    below_line: float
    radius: float
    entry_margin: float
    near_x1: float
    near_x2: float

    @property
    def made_x1(self) -> float:
        return float(self.span["made_x1"])

    @property
    def made_x2(self) -> float:
        return float(self.span["made_x2"])

    @property
    def exit_x1(self) -> float:
        return float(self.span["exit_x1"])

    @property
    def exit_x2(self) -> float:
        return float(self.span["exit_x2"])

    def in_passage_zone(self, cx: float, cy: float) -> bool:
        """Ball at the rim (touching it counts): blocks a miss, not a made call."""
        if self.legacy:
            return ball_crosses_scoring_zone(cx, cy, self.zone, RIM_ZONE_TOLERANCE_PX)
        return (
            self.near_x1 <= cx <= self.near_x2
            and self.top - self.radius <= cy <= self.bottom + self.radius
        )

    def under_rim_in_bounds(self, cx: float) -> bool:
        return self.near_x1 <= cx <= self.near_x2

    def exit_in_bounds(self, cx: float) -> bool:
        return self.exit_x1 <= cx <= self.exit_x2


def _build_geometry(
    zone: Dict[str, float], ball_diameter_px: Optional[float], span_mode: str
) -> _RimGeometry:
    span = scoring_span(zone, ball_diameter_px, span_mode)
    legacy = span_mode == SPAN_MODE_LEGACY_PX
    top, bottom = float(zone["y1"]), float(zone["y2"])
    height = bottom - top
    if legacy:
        radius = 0.0
        entry_margin = ENTRY_ABOVE_MARGIN_PX
        below_margin = height * 0.25
        near_x1, near_x2 = span["exit_x1"], span["exit_x2"]
    else:
        radius = float(span["ball_diameter_px"]) / 2.0
        entry_margin = radius
        below_margin = max(height * 0.25, radius)
        near_x1, near_x2 = span["exit_x1"] - radius, span["exit_x2"] + radius
    return _RimGeometry(
        zone=zone,
        span=span,
        legacy=legacy,
        top=top,
        bottom=bottom,
        below_line=bottom + below_margin,
        radius=radius,
        entry_margin=entry_margin,
        near_x1=float(near_x1),
        near_x2=float(near_x2),
    )


def _estimate_ball_diameter(
    ball_dets: Optional[pd.DataFrame],
    observed_frames: set,
    zone: Dict[str, float],
) -> Optional[float]:
    """
    Median apparent ball size (smaller box side) of accepted detections near the rim.

    The smaller side is used because motion blur stretches boxes along the
    direction of travel. ``None`` when fewer than ``MIN_BALL_SIZE_SAMPLES``
    qualify; the caller then falls back to the expected ball/rim ratio.
    """
    if ball_dets is None or ball_dets.empty:
        return None
    if not {"frame_index", "cx", "cy", "width", "height"} <= set(ball_dets.columns):
        return None
    rim_w = zone["x2"] - zone["x1"]
    sizes: List[float] = []
    for _, r in ball_dets.iterrows():
        if int(r["frame_index"]) not in observed_frames:
            continue
        w, h = as_float(r["width"]), as_float(r["height"])
        cx, cy = as_float(r["cx"]), as_float(r["cy"])
        if w is None or h is None or cx is None or cy is None or w <= 0 or h <= 0:
            continue
        if np.hypot(cx - zone["cx"], cy - zone["cy"]) > rim_w * APPROACH_DISTANCE_MULT:
            continue
        sizes.append(min(w, h))
    if len(sizes) < MIN_BALL_SIZE_SAMPLES:
        return None
    return float(np.median(sizes))


def _observed_points(post_release: pd.DataFrame) -> List[Obs]:
    return [
        (int(f), float(x), float(y))
        for f, x, y in zip(post_release["frame_index"], post_release["cx"], post_release["cy"])
    ]


def _slope(p: Obs, q: Obs) -> float:
    """Image-space vertical velocity from ``p`` to ``q`` (positive = downward)."""
    return (q[2] - p[2]) / max(q[0] - p[0], 1)


def _apex_index(obs: List[Obs], geom: _RimGeometry) -> int:
    """
    Index of the highest observed point before the ball first falls below the rim.

    Points up to and including it are the rising phase: they can neither enter
    the rim from above nor count against a miss.
    """
    best = 0
    reached_rim_height = False
    for i, (_, _, cy) in enumerate(obs):
        if cy <= geom.bottom:
            reached_rim_height = True
        if reached_rim_height and cy > geom.below_line:
            break
        if cy < obs[best][2]:
            best = i
    return best


def _first_descending_crossing(obs: List[Obs], geom: _RimGeometry) -> Optional[int]:
    """
    Index ``i`` such that ``obs[i] -> obs[i + 1]`` is the first observed step that
    crosses the rim-top line downward. Upward crossings never qualify.
    """
    for i in range(len(obs) - 1):
        a, b = obs[i], obs[i + 1]
        if a[2] < geom.top <= b[2] and _slope(a, b) >= MIN_DOWNWARD_VY:
            return i
    return None


def _x_at_line(a: Obs, b: Obs, y: float) -> float:
    t = (y - a[2]) / (b[2] - a[2])
    return a[1] + t * (b[1] - a[1])


def _clearly_above(obs: List[Obs], i: int, geom: _RimGeometry, max_gap: int) -> bool:
    """
    The ball was observed clearly above the rim-top line just before it crossed.

    Walks back from the crossing step through closely spaced observations that
    keep moving down toward it; one of them must sit at least the entry margin
    above the line. A ball that merely hugs the line while moving sideways, or
    that was last seen well above it before a long unobserved stretch, does not
    qualify.
    """
    limit = geom.top - geom.entry_margin
    k = i
    while k >= 0:
        if obs[k][2] < limit:
            return True
        if k == 0:
            return False
        c, nxt = obs[k - 1], obs[k]
        if nxt[0] - c[0] > max_gap + 1 or c[2] > nxt[2] + UPWARD_JITTER_TOLERANCE_PX:
            return False
        k -= 1
    return False


def _apply_link_fields(base: Dict[str, Any], link: ReleaseLinkResult) -> None:
    base["release_linked_track"] = int(link.linked)
    base["valid_points_near_release"] = link.valid_near_release
    base["release_link_method"] = link.method
    base["distance_first_ball_to_release"] = (
        round(link.distance_first_ball_to_release, 2)
        if link.distance_first_ball_to_release is not None
        else np.nan
    )
    base["distance_first_ball_to_corridor"] = (
        round(link.distance_first_ball_to_corridor, 2)
        if link.distance_first_ball_to_corridor is not None
        else np.nan
    )
    base["moving_toward_rim"] = int(link.moving_toward_rim)


def _base_row(
    shot_id: int,
    start_frame: int,
    release_frame: int,
    end_frame: int,
    win_start: int,
    win_end: int,
) -> Dict[str, Any]:
    return {
        "shot_id": shot_id,
        "attempt_start_frame": start_frame,
        "release_frame": release_frame,
        "attempt_end_frame": end_frame,
        "search_start_frame": win_start,
        "search_end_frame": win_end,
        "outcome": "uncertain",
        "outcome_confidence": 0.0,
        "outcome_frame": release_frame,
        "make_miss_reason": "",
        "hoop_x1": np.nan,
        "hoop_y1": np.nan,
        "hoop_x2": np.nan,
        "hoop_y2": np.nan,
        "rim_x1": np.nan,
        "rim_y1": np.nan,
        "rim_x2": np.nan,
        "rim_y2": np.nan,
        "ball_track_confidence": 0.0,
        "hoop_confidence": 0.0,
        "release_linked_track": 0,
        "valid_points_near_release": 0,
        "valid_points_near_hoop": 0,
        "non_interpolated_points_near_hoop": 0,
        "used_interpolation_for_outcome": 0,
        "release_link_method": "not_linked",
        "distance_first_ball_to_release": np.nan,
        "distance_first_ball_to_corridor": np.nan,
        "moving_toward_rim": 0,
        "evidence_level": "",
        "max_gap_frames": np.nan,
        "rim_entry_frame": np.nan,
        "ball_diameter_px": np.nan,
        "ball_diameter_source": "",
        "scoring_span_x1": np.nan,
        "scoring_span_x2": np.nan,
    }


def _evaluate_shot(
    shot_row: pd.Series,
    ball_tracks: pd.DataFrame,
    hoop_dets: pd.DataFrame,
    fps: float,
    manual_hoop_box: Optional[Dict[str, float]],
    hoop_detection_method: str,
    pose_df: Optional[pd.DataFrame] = None,
    manual_rim_zone: Optional[Dict[str, float]] = None,
    hoop_unavailable_reason: Optional[str] = None,
    ball_dets: Optional[pd.DataFrame] = None,
    hoop_box_kind: str = HOOP_BOX_KIND_HOOP,
    scoring_span_mode: str = DEFAULT_SPAN_MODE,
) -> Dict[str, Any]:
    shot_id = int(shot_row["shot_id"])
    start_frame = int(shot_row["start_frame"])
    release_frame = int(shot_row["peak_frame"])
    end_frame = int(shot_row["end_frame"])
    shooting_side = str(shot_row.get("shooting_side", "right"))

    pre = int(round(PRE_WINDOW_SEC * fps))
    post = int(round(POST_WINDOW_SEC * fps))
    win_start = max(0, start_frame - pre)
    win_end = end_frame + post

    base = _base_row(shot_id, start_frame, release_frame, end_frame, win_start, win_end)

    hoop_box: Optional[Dict[str, float]] = None
    hoop_conf = 0.0

    if manual_hoop_box is not None and hoop_detection_method == "manual_config":
        hoop_box, hoop_conf = _hoop_from_manual(manual_hoop_box)
    else:
        window_hoops = hoop_dets[
            (hoop_dets["frame_index"] >= win_start)
            & (hoop_dets["frame_index"] <= win_end)
        ]
        hoop_box, hoop_conf = _stable_hoop_box(window_hoops)
        if hoop_box is None or len(window_hoops) < MIN_HOOP_DETECTIONS:
            if manual_hoop_box is not None:
                hoop_box, hoop_conf = _hoop_from_manual(manual_hoop_box)
            else:
                base["make_miss_reason"] = _hoop_unavailable_text(hoop_unavailable_reason)
                return base

    rim_zone = resolve_rim_scoring_zone(hoop_box, manual_rim_zone, hoop_box_kind)
    if rim_zone is None:
        base["make_miss_reason"] = _hoop_unavailable_text(hoop_unavailable_reason)
        return base

    base["hoop_confidence"] = round(hoop_conf, 4)
    base["hoop_x1"] = round(hoop_box["x1"], 2)
    base["hoop_y1"] = round(hoop_box["y1"], 2)
    base["hoop_x2"] = round(hoop_box["x2"], 2)
    base["hoop_y2"] = round(hoop_box["y2"], 2)
    base["rim_x1"] = round(rim_zone["x1"], 2)
    base["rim_y1"] = round(rim_zone["y1"], 2)
    base["rim_x2"] = round(rim_zone["x2"], 2)
    base["rim_y2"] = round(rim_zone["y2"], 2)

    # Observed points carry the evidence. Interpolated points are kept in a
    # separate, still-flagged view so the logic can tell when the estimated
    # path crosses the rim without being observed.
    observed = _observed_ball_tracks(ball_tracks)
    usable = _usable_ball_tracks(ball_tracks)
    window_ball = observed[
        (observed["frame_index"] >= win_start) & (observed["frame_index"] <= win_end)
    ]
    post_release = window_ball[window_ball["frame_index"] >= release_frame].sort_values(
        "frame_index"
    )
    post_usable = usable[
        (usable["frame_index"] >= release_frame) & (usable["frame_index"] <= win_end)
    ].sort_values("frame_index")

    geom = _build_geometry(
        rim_zone,
        _estimate_ball_diameter(
            ball_dets, set(window_ball["frame_index"].astype(int)), rim_zone
        ),
        scoring_span_mode,
    )
    diameter = geom.span["ball_diameter_px"]
    base["ball_diameter_px"] = round(float(diameter), 2) if diameter is not None else np.nan
    base["ball_diameter_source"] = geom.span["ball_diameter_source"]
    base["scoring_span_x1"] = round(geom.made_x1, 2)
    base["scoring_span_x2"] = round(geom.made_x2, 2)

    # A ball-first attempt knows where the ball itself was at the release. It
    # needs no wrist, which may be missing or belong to someone else.
    ball_x, ball_y = as_float(shot_row.get("release_ball_x")), as_float(shot_row.get("release_ball_y"))
    if ball_x is not None and ball_y is not None:
        release_pt: Optional[Tuple[float, float]] = (ball_x, ball_y)
    else:
        release_pt = _release_point(pose_df, release_frame, shooting_side)
    link = analyze_release_linkage(
        window_ball, release_frame, release_pt, rim_zone, hoop_box
    )
    _apply_link_fields(base, link)

    valid_near_hoop, non_interp_near_hoop = _count_hoop_points(post_usable, rim_zone)
    base["valid_points_near_hoop"] = valid_near_hoop
    base["non_interpolated_points_near_hoop"] = non_interp_near_hoop

    # Stage 1: observed post-release ball detections
    if post_release.empty:
        base["make_miss_reason"] = "uncertain: insufficient valid ball track near hoop"
        return base

    ball_conf = float(
        post_release["smoothed_confidence"].mean()
        if "smoothed_confidence" in post_release.columns
        else post_release["confidence"].mean()
    )
    base["ball_track_confidence"] = round(ball_conf, 4)

    # Stage 2: release linkage
    if not link.linked:
        base["make_miss_reason"] = "uncertain: ball track not linked to release"
        base["outcome_confidence"] = round(min(0.3, hoop_conf * 0.15), 4)
        return base

    # Stage 3: approach rim/scoring zone
    if non_interp_near_hoop < MIN_NON_INTERP_NEAR_HOOP:
        base["make_miss_reason"] = "uncertain: insufficient valid ball track near hoop"
        base["outcome_confidence"] = round(min(0.35, hoop_conf * 0.2 + ball_conf * 0.1), 4)
        return base

    rim_bottom = geom.bottom
    below_line = geom.below_line

    def _uncertain(reason: str, conf: float) -> Dict[str, Any]:
        base["make_miss_reason"] = reason
        base["outcome_confidence"] = round(conf, 4)
        return base

    low_conf = min(0.32, hoop_conf * 0.15 + ball_conf * 0.1)

    # Stage 4: rim entry and passage. Only observed points are evidence. The
    # rising phase (up to the apex) is ignored: it can neither enter the rim
    # from above nor block a made or missed call.
    obs = _observed_points(post_release)
    apex_i = _apex_index(obs, geom)
    apex_frame = obs[apex_i][0]

    if hoop_box_kind == HOOP_BOX_KIND_RIM and not geom.legacy:
        return _judge_rim_box(
            base, obs, apex_i, geom, link, ball_tracks, ball_dets, post_usable,
            fps, hoop_conf, ball_conf,
        )

    cross_i = _first_descending_crossing(obs, geom)

    if cross_i is not None:
        x_top = _x_at_line(obs[cross_i], obs[cross_i + 1], geom.top)
        if geom.made_x1 <= x_top <= geom.made_x2:
            return _judge_rim_passage(
                base, obs, cross_i, geom, link, ball_tracks, post_usable,
                fps, hoop_conf, ball_conf, ball_dets,
            )
        if geom.near_x1 <= x_top <= geom.near_x2:
            return _uncertain(
                "uncertain: ambiguous ball trajectory (rim-top line crossed at the "
                "edge of the rim, outside the span for a made call: no observed "
                "entry from above the rim)",
                low_conf,
            )

    # No usable descending entry inside the rim span. Ball points at the rim
    # during the descent still block a missed call.
    non_interp_in_rim: List[int] = []
    interp_in_rim: List[int] = []
    for _, brow in post_usable.iterrows():
        fi = int(brow["frame_index"])
        if fi <= apex_frame or not geom.in_passage_zone(float(brow["cx"]), float(brow["cy"])):
            continue
        (interp_in_rim if _is_interpolated(brow) else non_interp_in_rim).append(fi)

    used_interp = _interpolation_gate(len(non_interp_in_rim), len(interp_in_rim))
    base["used_interpolation_for_outcome"] = int(used_interp)
    if used_interp:
        return _uncertain(
            "uncertain: ambiguous ball trajectory "
            "(scoring-zone crossing relies on interpolated points)",
            low_conf,
        )
    if non_interp_in_rim:
        return _uncertain(
            "uncertain: ambiguous ball trajectory "
            "(no observed entry from above the rim)",
            low_conf,
        )

    # Stage 5: missed. Requires positive, continuous evidence that the ball
    # reached rim height near the hoop and then fell below the rim without any
    # observed or interpolated point at the rim during the descent. A track that
    # just ends, or has a hole while passing rim height, stays uncertain.
    near_obs = [p for p in obs if _near_rim_zone(p[1], p[2], rim_zone)]
    at_height = [p for p in near_obs if p[2] <= rim_bottom]
    below_pt: Optional[Obs] = None
    last_at_height: Optional[Obs] = None
    if at_height:
        first_at_height_frame = at_height[0][0]
        for p in obs:
            if p[0] <= first_at_height_frame:
                continue
            if p[2] > below_line:
                below_pt = p
                break
        if below_pt is not None:
            prior = [p for p in at_height if p[0] < below_pt[0]]
            last_at_height = prior[-1] if prior else None

    if below_pt is not None and last_at_height is not None:
        if _has_rejected_jump_between(
            ball_tracks, last_at_height[0], below_pt[0], ball_dets=ball_dets, rim_zone=rim_zone
        ):
            return _uncertain(
                "uncertain: ambiguous ball trajectory (rejected ball jump near rim)",
                min(0.32, hoop_conf * 0.15),
            )
        if _frames_contiguous(post_usable, last_at_height[0], below_pt[0]):
            gap = below_pt[0] - last_at_height[0] - 1
            conf = min(0.62, 0.32 + hoop_conf * 0.15 + ball_conf * 0.12)
            base.update(
                {
                    "outcome": "missed",
                    "outcome_confidence": round(conf, 4),
                    "outcome_frame": below_pt[0],
                    "evidence_level": EVIDENCE_OCCLUDED if gap > 0 else EVIDENCE_CLEAN,
                    "max_gap_frames": gap,
                    "make_miss_reason": (
                        "missed: ball reached rim height near hoop and fell below "
                        "the rim without entering the scoring zone"
                    ),
                }
            )
            return base
        return _uncertain(
            "uncertain: ambiguous ball trajectory "
            "(unobserved gap while ball passed rim height)",
            low_conf,
        )

    return _uncertain(
        "uncertain: insufficient valid ball track near hoop "
        "(no observed descent past the rim)",
        min(0.35, hoop_conf * 0.2 + ball_conf * 0.12),
    )


def _interpolation_gate(n_observed: int, n_interpolated: int) -> bool:
    """True when the rim crossing would rest mostly on interpolated points."""
    if n_interpolated == 0:
        return False
    if n_observed == 0:
        return True
    return n_interpolated / (n_observed + n_interpolated) > MAX_INTERP_RATIO_FOR_OUTCOME


def _judge_rim_passage(
    base: Dict[str, Any],
    obs: List[Obs],
    cross_i: int,
    geom: _RimGeometry,
    link: ReleaseLinkResult,
    ball_tracks: pd.DataFrame,
    post_usable: pd.DataFrame,
    fps: float,
    hoop_conf: float,
    ball_conf: float,
    ball_dets: Optional[pd.DataFrame] = None,
    interpolation_gate: bool = True,
) -> Dict[str, Any]:
    """
    Decide made vs uncertain for a ball whose first descending crossing of the
    rim-top line is inside the made span. Never returns ``missed``: a ball that
    went down through the rim span without a clean observed passage is ambiguous.

    The passage is the run of observed points from the last point above the
    rim to the first point observed below it. Unobserved stretches inside it
    are allowed only up to ``max_rim_occlusion_frames(fps)`` frames in total,
    and only when the ball was observed descending inside the rim's ends just
    before each stretch and observed inside the ends just after it.
    Interpolated points are never part of the evidence.
    """
    limit = max_rim_occlusion_frames(fps)
    low_conf = min(0.32, hoop_conf * 0.15 + ball_conf * 0.1)

    def uncertain(reason: str, conf: float = low_conf) -> Dict[str, Any]:
        base["make_miss_reason"] = reason
        base["outcome_confidence"] = round(conf, 4)
        return base

    a, b = obs[cross_i], obs[cross_i + 1]
    base["rim_entry_frame"] = b[0]

    if not _clearly_above(obs, cross_i, geom, limit):
        return uncertain(
            "uncertain: ambiguous ball trajectory (no observed entry from above the rim)"
        )

    # First observed point below the rim, and whether the ball left the rim
    # region any other way (sideways or back up) before that.
    exit_i: Optional[int] = None
    left_zone_not_below = False
    last_in_zone_frame = b[0]
    for k in range(cross_i + 1, len(obs)):
        fi, cx, cy = obs[k]
        if cy > geom.below_line:
            exit_i = k
            break
        if geom.in_passage_zone(cx, cy):
            last_in_zone_frame = fi
            continue
        if cy > geom.bottom and geom.under_rim_in_bounds(cx):
            # Directly under the rim, between the zone and the below line:
            # still on the way out through the bottom.
            continue
        left_zone_not_below = True

    span_end = obs[exit_i][0] if exit_i is not None else last_in_zone_frame
    if _has_rejected_jump_between(
        ball_tracks, a[0], span_end, ball_dets=ball_dets, rim_zone=geom.zone
    ):
        return uncertain(
            "uncertain: ambiguous ball trajectory (rejected ball jump near rim)",
            min(0.32, hoop_conf * 0.15),
        )

    if exit_i is not None and (
        left_zone_not_below or not geom.exit_in_bounds(obs[exit_i][1])
    ):
        return uncertain(
            "uncertain: ball entered scoring zone but exited outside rim bounds"
        )
    if left_zone_not_below:
        return uncertain(
            "uncertain: ball entered scoring zone but left it without "
            "passing below the rim"
        )
    if exit_i is None:
        return uncertain(
            "uncertain: ambiguous ball trajectory (no observed exit below the rim)"
        )

    chain = obs[cross_i : exit_i + 1]
    gaps = [chain[k + 1][0] - chain[k][0] - 1 for k in range(len(chain) - 1)]
    hidden = sum(gaps)
    base["max_gap_frames"] = max(gaps)

    # The hidden-frame limit below already bounds the unobserved part of the
    # passage. The interpolation gate additionally rejects a short hole that
    # the tracker happened to gap-fill (holes over 3 frames are never
    # filled), so the rim-box rules skip it.
    if hidden > 0 and interpolation_gate:
        interp_in_zone = observed_in_zone = 0
        for _, brow in post_usable.iterrows():
            fi = int(brow["frame_index"])
            if not (a[0] < fi < chain[-1][0]):
                continue
            if not geom.in_passage_zone(float(brow["cx"]), float(brow["cy"])):
                continue
            if _is_interpolated(brow):
                interp_in_zone += 1
            else:
                observed_in_zone += 1
        if _interpolation_gate(observed_in_zone, interp_in_zone):
            base["used_interpolation_for_outcome"] = 1
            return uncertain(
                "uncertain: ambiguous ball trajectory "
                "(scoring-zone crossing relies on interpolated points)"
            )

    if hidden > limit:
        return uncertain(
            "uncertain: ambiguous ball trajectory "
            f"(unobserved gap during rim passage: {hidden} frame(s) hidden, "
            f"limit {limit} at {fps:g} fps)"
        )

    baseline = max(1, int(round(DESCENT_BASELINE_SEC * float(fps))))
    for k, gap in enumerate(gaps):
        if gap <= 0:
            continue
        j = cross_i + k
        before_gap, after_gap = obs[j], obs[j + 1]
        # Descent is measured over about the same time at any frame rate
        # (one frame at 30 fps, two at 60 fps): at 60 fps a ball slowing in
        # the net moves about 1 px per frame, which is within detection jitter.
        prev = None
        for m in range(j - 1, -1, -1):
            if prev is not None and before_gap[0] - obs[m][0] > baseline:
                break
            if before_gap[0] - obs[m][0] > limit + 1:
                break
            prev = obs[m]
        descending_before = prev is not None and _slope(prev, before_gap) >= MIN_DOWNWARD_VY
        if not descending_before:
            return uncertain(
                "uncertain: ambiguous ball trajectory "
                "(ball not observed descending before the unobserved gap at the rim)"
            )
        if not (geom.exit_in_bounds(before_gap[1]) and geom.exit_in_bounds(after_gap[1])):
            return uncertain(
                "uncertain: ambiguous ball trajectory "
                "(ball not observed inside the rim span on both sides of the unobserved gap)"
            )

    if any(
        chain[k + 1][2] - chain[k][2] < -UPWARD_JITTER_TOLERANCE_PX
        for k in range(len(chain) - 1)
    ) or _slope(a, chain[-1]) < MIN_DOWNWARD_VY:
        return uncertain(
            "uncertain: ambiguous ball trajectory "
            "(no consistent downward motion through the rim passage)"
        )

    link_ok = link.method == "near_release" or (
        link.method == "trajectory_corridor" and hidden == 0 and len(chain) >= 4
    )
    if not link_ok:
        return uncertain(
            "uncertain: ambiguous ball trajectory "
            "(scoring-zone passage evidence too weak for a made call)",
            min(0.35, hoop_conf * 0.2 + ball_conf * 0.12),
        )

    occluded = hidden > 0
    conf = min(0.65 if occluded else 0.82, 0.4 + hoop_conf * 0.2 + ball_conf * 0.2)
    if occluded:
        reason = (
            "made: ball crossed the rim-top line descending inside the rim span, was "
            f"unobserved for {hidden} frame(s) (limit {limit}), then observed below "
            "the rim inside the span with consistent downward motion"
        )
    else:
        reason = (
            "made: ball entered scoring zone from above with downward "
            "motion and continued below rim within rim bounds"
        )
    base.update(
        {
            "outcome": "made",
            "outcome_confidence": round(conf, 4),
            "outcome_frame": b[0],
            "evidence_level": EVIDENCE_OCCLUDED if occluded else EVIDENCE_CLEAN,
            "make_miss_reason": reason,
        }
    )
    return base


def _net_fall_ratio(
    obs: List[Obs], cross_i: int, geom: _RimGeometry, fps: float
) -> Optional[float]:
    """
    Fall speed one rim width below the rim, divided by free-fall speed there.

    Free fall starts at the ball's last observed high point before it crossed
    the rim-top line (``obs[cross_i]``), so a bounce on the rim restarts it.
    The rim's own width gives the scale (pixels per metre at the rim). About
    1.0 means nothing slowed the ball below the rim. A low value does NOT prove
    a make: touching the rim on the way down slows the ball too.

    ``None`` when the high point or the fall was not observed well enough.
    """
    rim_w = geom.zone["x2"] - geom.zone["x1"]
    if rim_w <= 0 or fps <= 0:
        return None
    max_gap = max_rim_occlusion_frames(fps)

    top_i = cross_i
    rise_seen = False
    for k in range(cross_i - 1, -1, -1):
        if obs[k + 1][0] - obs[k][0] > max_gap + 1:
            break
        if obs[k][2] > obs[top_i][2] + UPWARD_JITTER_TOLERANCE_PX:
            rise_seen = True
            break
        if obs[k][2] < obs[top_i][2]:
            top_i = k
    if not rise_seen:
        # The real high point may be earlier and higher: free fall unknown.
        return None

    depth_y = geom.bottom + rim_w
    band = NET_FALL_BAND_RIM_WIDTHS * rim_w
    fall: List[Obs] = []
    for p, q in zip(obs[cross_i:], obs[cross_i + 1 :]):
        if q[2] < p[2] - UPWARD_JITTER_TOLERANCE_PX or q[2] > depth_y + band:
            break
        if q[2] >= depth_y - band:
            fall.append(q)
    if len(fall) < MIN_NET_FALL_POINTS:
        return None
    speed = float(np.polyfit([p[0] for p in fall], [p[2] for p in fall], 1)[0]) * fps
    gravity_px = GRAVITY_M_S2 * rim_w / RIM_DIAMETER_M
    return speed / float(np.sqrt(2.0 * gravity_px * (depth_y - obs[top_i][2])))


def _judge_rim_box(
    base: Dict[str, Any],
    obs: List[Obs],
    apex_i: int,
    geom: _RimGeometry,
    link: ReleaseLinkResult,
    ball_tracks: pd.DataFrame,
    ball_dets: Optional[pd.DataFrame],
    post_usable: pd.DataFrame,
    fps: float,
    hoop_conf: float,
    ball_conf: float,
) -> Dict[str, Any]:
    """
    Made / missed / uncertain when the confirmed box is the rim itself.

    The call is decided by the ball's final descent past the rim: the first
    observed point below the rim after the ball was at rim height near the
    hoop (the "exit"). Bounces, rolls and touches on the rim before that are
    allowed, because most misses touch the rim.

    - made: the exit is inside the made span (the rim's ends shrunk by
      ``SCORING_SPAN_SHRINK_BALL_DIAMETERS`` ball diameters per side) and the
      last descending crossing of the rim-top line before it is in the made
      span too; the passage itself must pass ``_judge_rim_passage``.
    - missed: the exit's centre is outside the rim's ends, and the ball was
      tracked without a hole from its last point at rim height to the exit.
      A ball centre outside the rim's ends cannot be inside the rim.
    - uncertain: everything else, including an exit between the made span and
      the rim's ends.
    """
    zone = geom.zone
    low_conf = min(0.32, hoop_conf * 0.15 + ball_conf * 0.1)

    def uncertain(reason: str, conf: float = low_conf) -> Dict[str, Any]:
        base["make_miss_reason"] = reason
        base["outcome_confidence"] = round(conf, 4)
        return base

    exit_i: Optional[int] = None
    reached_rim_height = False
    for k in range(apex_i, len(obs)):
        _, cx, cy = obs[k]
        if cy <= geom.bottom and _near_rim_zone(cx, cy, zone):
            reached_rim_height = True
        elif reached_rim_height and cy > geom.below_line:
            exit_i = k
            break
    if exit_i is None:
        return uncertain(
            "uncertain: insufficient valid ball track near hoop "
            "(no observed descent past the rim)",
            min(0.35, hoop_conf * 0.2 + ball_conf * 0.12),
        )

    last_at_height_i = max(k for k in range(apex_i, exit_i) if obs[k][2] <= geom.bottom)
    last_at_height, exit_pt = obs[last_at_height_i], obs[exit_i]
    exit_x = exit_pt[1]

    cross_i: Optional[int] = None
    for k in range(apex_i, exit_i):
        a, b = obs[k], obs[k + 1]
        if a[2] < geom.top <= b[2] and _slope(a, b) >= MIN_DOWNWARD_VY:
            cross_i = k

    if geom.made_x1 <= exit_x <= geom.made_x2:
        if cross_i is None:
            return uncertain(
                "uncertain: ambiguous ball trajectory (no observed entry from above the rim)"
            )
        x_top = _x_at_line(obs[cross_i], obs[cross_i + 1], geom.top)
        if not geom.made_x1 <= x_top <= geom.made_x2:
            return uncertain(
                "uncertain: ambiguous ball trajectory (rim-top line crossed at the "
                "edge of the rim, outside the span for a made call)"
            )
        fall_ratio = _net_fall_ratio(obs, cross_i, geom, fps)
        if fall_ratio is not None and fall_ratio >= MAX_NET_FALL_RATIO:
            return uncertain(
                "uncertain: ball fell below the rim at full free-fall speed "
                f"({fall_ratio:.0%}), so it may have dropped in front of or "
                "behind the net"
            )
        return _judge_rim_passage(
            base, obs, cross_i, geom, link, ball_tracks, post_usable,
            fps, hoop_conf, ball_conf, ball_dets, interpolation_gate=False,
        )

    if geom.exit_x1 <= exit_x <= geom.exit_x2:
        return uncertain(
            "uncertain: ambiguous ball trajectory (ball dropped below the rim at "
            "the edge of the rim)"
        )

    # Exit centre outside the rim's ends: a miss if the ball was followed
    # from rim height to the exit without a hole.
    if _has_rejected_jump_between(
        ball_tracks, last_at_height[0], exit_pt[0], ball_dets=ball_dets, rim_zone=zone
    ):
        return uncertain(
            "uncertain: ambiguous ball trajectory (rejected ball jump near rim)",
            min(0.32, hoop_conf * 0.15),
        )
    if not _frames_contiguous(post_usable, last_at_height[0], exit_pt[0]):
        return uncertain(
            "uncertain: ambiguous ball trajectory "
            "(unobserved gap while ball passed rim height)"
        )
    gap = exit_pt[0] - last_at_height[0] - 1
    touched = any(
        geom.in_passage_zone(cx, cy) for f, cx, cy in obs[apex_i:exit_i] if f > obs[apex_i][0]
    )
    conf = min(0.62, 0.32 + hoop_conf * 0.15 + ball_conf * 0.12)
    base.update(
        {
            "outcome": "missed",
            "outcome_confidence": round(conf, 4),
            "outcome_frame": exit_pt[0],
            "evidence_level": EVIDENCE_OCCLUDED if gap > 0 else EVIDENCE_CLEAN,
            "max_gap_frames": gap,
            "make_miss_reason": (
                "missed: ball came down at the rim and fell below it outside the rim's ends"
                if touched
                else "missed: ball reached rim height near hoop and fell below "
                "the rim without entering the scoring zone"
            ),
        }
    )
    return base


def _hoop_unavailable_text(detail: Optional[str]) -> str:
    """Reason text for attempts that have no usable hoop location."""
    if detail:
        return f"{REASON_NO_VALIDATED_HOOP} ({detail})"
    return "uncertain: hoop unavailable"


def detect_shot_outcomes(
    shot_attempts: pd.DataFrame,
    ball_tracks: pd.DataFrame,
    detections: pd.DataFrame,
    fps: float,
    manual_hoop_box: Optional[Dict[str, float]] = None,
    hoop_detection_method: str = "none",
    ball_detection_method: str = "none",
    pose_df: Optional[pd.DataFrame] = None,
    manual_rim_zone: Optional[Dict[str, float]] = None,
    hoop_unavailable_reason: Optional[str] = None,
    hoop_box_kind: str = HOOP_BOX_KIND_HOOP,
    scoring_span_mode: str = DEFAULT_SPAN_MODE,
) -> pd.DataFrame:
    """
    Estimate made/missed/uncertain outcomes with staged release-linked evidence.

    ``hoop_box_kind="rim"`` states that the hoop box is itself the rim (its
    left/right ends are the rim span); the default ``"hoop"`` keeps deriving the
    inner zone from a broad hoop box. ``scoring_span_mode`` selects how the made
    span is derived from the rim span (``"legacy_zone_px_tolerance"`` reproduces
    the earlier fixed +/-10 px widening for comparison).

    ``hoop_unavailable_reason`` explains why no hoop could be used (for example
    a rejected automatic rim estimate); it is stored in ``make_miss_reason`` for
    every attempt that has no hoop.
    """
    if shot_attempts.empty:
        return _empty_outcomes_df()

    if hoop_unavailable_reason or (
        ball_detection_method == "none" and hoop_detection_method == "none"
    ):
        rows = []
        for _, row in shot_attempts.iterrows():
            win_start = max(
                0, int(row["start_frame"]) - int(round(PRE_WINDOW_SEC * fps))
            )
            win_end = int(row["end_frame"]) + int(round(POST_WINDOW_SEC * fps))
            r = _base_row(
                int(row["shot_id"]),
                int(row["start_frame"]),
                int(row["peak_frame"]),
                int(row["end_frame"]),
                win_start,
                win_end,
            )
            r["make_miss_reason"] = _hoop_unavailable_text(hoop_unavailable_reason)
            rows.append(r)
        return pd.DataFrame(rows)

    hoop_dets = pd.DataFrame(columns=["frame_index", "confidence", "x1", "y1", "x2", "y2"])
    if not detections.empty and "class_name" in detections.columns:
        hoop_dets = detections[
            detections["class_name"].str.lower().isin(HOOP_LIKE_CLASSES)
        ].copy()

    ball_dets = pd.DataFrame()
    if not detections.empty and "class_name" in detections.columns:
        ball_dets = detections[
            detections["class_name"].str.lower().isin(BALL_CLASSES)
        ].copy()

    rows = [
        _evaluate_shot(
            row,
            ball_tracks,
            hoop_dets,
            fps,
            manual_hoop_box,
            hoop_detection_method,
            pose_df=pose_df,
            manual_rim_zone=manual_rim_zone,
            hoop_unavailable_reason=hoop_unavailable_reason,
            ball_dets=ball_dets,
            hoop_box_kind=hoop_box_kind,
            scoring_span_mode=scoring_span_mode,
        )
        for _, row in shot_attempts.iterrows()
    ]
    return pd.DataFrame(rows)


def summarize_outcomes(outcomes: pd.DataFrame) -> Dict[str, Any]:
    if outcomes.empty:
        return {
            "estimated_makes": 0,
            "estimated_misses": 0,
            "uncertain_outcomes": 0,
            "known_outcomes": 0,
            "estimated_fg_percent": None,
        }

    makes = int((outcomes["outcome"] == "made").sum())
    misses = int((outcomes["outcome"] == "missed").sum())
    uncertain = int((outcomes["outcome"] == "uncertain").sum())
    known = makes + misses
    fg = round(100.0 * makes / known, 2) if known > 0 else None

    return {
        "estimated_makes": makes,
        "estimated_misses": misses,
        "uncertain_outcomes": uncertain,
        "known_outcomes": known,
        "estimated_fg_percent": fg,
    }


def save_shot_outcomes(df: pd.DataFrame, output_path: Path) -> Path:
    output_path = Path(output_path)
    if df.empty:
        df = _empty_outcomes_df()
    else:
        for col in OUTCOME_CSV_COLUMNS:
            if col not in df.columns:
                df[col] = np.nan
        df = df[OUTCOME_CSV_COLUMNS]
    df.to_csv(output_path, index=False)
    return output_path
