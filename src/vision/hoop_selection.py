"""Select a session-level hoop box from noisy automatic hoop detections.

An automatic hoop is only ever an *estimate*. The selector returns a box only
when the detections themselves support one location: a single cluster must
dominate the session's hoop detections, persist over time, be spatially
stable, and not sit on the shooter's release points. When that evidence is
missing it returns no hoop, so outcomes stay ``uncertain`` instead of being
computed against a guessed location.

When several hoops persist in view (a second basket down the court), detection
counts cannot tell which one is being shot at. There every ball that falls past
a rim votes for that rim (``hoop_arc_votes``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from src.vision.hoop_zones import EXPECTED_BALL_TO_RIM_RATIO

AUTO_HOOP_CLASSES = ("hoop", "rim", "basket")
# Everything the outcome logic would treat as a hoop location.
OUTCOME_HOOP_LIKE_CLASSES = ("hoop", "rim", "basket", "backboard")

# Evidence gates for accepting an automatic hoop estimate.
MIN_SUPPORT_DETECTIONS = 12
MIN_SUPPORT_SHARE = 0.60
MIN_DISTINCT_SECONDS = 3
MAX_CENTER_IQR_FRACTION = 0.35
MAX_RELEASE_POINTS_INSIDE_SHARE = 0.5

# Arc votes: one hoop must win clearly, or the votes do not decide.
MIN_ARC_VOTES = 3
MIN_ARC_VOTE_SHARE = 0.75
# A ball at the rim's depth is about half as wide as the rim. A near ball seen
# in front of a distant rim is far too big for it, and does not vote.
MIN_VOTE_BALL_TO_RIM = 0.5 * EXPECTED_BALL_TO_RIM_RATIO
MAX_VOTE_BALL_TO_RIM = 1.5 * EXPECTED_BALL_TO_RIM_RATIO
ARC_VOTE_REACH_RIM_WIDTHS = 2.0  # sideways, from the rim's centre
ARC_VOTE_HEIGHT_RIM_WIDTHS = 3.0  # above the rim
ARC_VOTE_FALL_SEC = 0.25  # from above the rim to below it
ARC_VOTE_LOOKBACK_SEC = 0.1
ARC_VOTE_MIN_FALL_RIM_WIDTHS = 0.1  # over the lookback: a still object never votes
ARC_VOTE_COOLDOWN_SEC = 1.0  # bounces of one shot are one vote

# How the hoop location used for outcomes was established.
CALIBRATION_MANUAL = "manual_confirmed"
CALIBRATION_AUTO_UNCONFIRMED = "automatic_estimate_unconfirmed"
CALIBRATION_AUTO_REJECTED = "automatic_estimate_rejected"
CALIBRATION_AUTO_CONFIRMED = "automatic_estimate_user_confirmed"
CALIBRATION_DETECTOR_UNCONFIRMED = "detector_estimate_unconfirmed"
CALIBRATION_DETECTOR_CONFIRMED = "detector_estimate_user_confirmed"
CALIBRATION_NONE = "none"

STATUS_ACCEPTED = "accepted_unconfirmed"
STATUS_REJECTED = "rejected"
STATUS_NO_DETECTIONS = "no_detections"


@dataclass
class HoopSelection:
    """Outcome of automatic hoop selection for one session."""

    box: Optional[Dict[str, float]]
    status: str
    reason: str
    diagnostics: Dict[str, Any] = field(default_factory=dict)


def release_points_from_pose(pose_df: pd.DataFrame, grouped_attempts) -> List[Dict[str, float]]:
    points: List[Dict[str, float]] = []
    if pose_df is None or pose_df.empty or not grouped_attempts:
        return points
    for attempt in grouped_attempts:
        release_frame = int(attempt.peak_frame)
        rows = pose_df[pose_df["frame_index"] == release_frame]
        if rows.empty:
            continue
        row = rows.iloc[0]
        side = attempt.shooting_side if attempt.shooting_side in ("left", "right") else "right"
        wx = row.get(f"{side}_wrist_x")
        wy = row.get(f"{side}_wrist_y")
        if pd.isna(wx) or pd.isna(wy):
            other = "left" if side == "right" else "right"
            wx = row.get(f"{other}_wrist_x")
            wy = row.get(f"{other}_wrist_y")
        if pd.isna(wx) or pd.isna(wy):
            continue
        points.append(
            {
                "shot_id": float(attempt.shot_id),
                "frame_index": float(release_frame),
                "x": float(wx),
                "y": float(wy),
            }
        )
    return points


def _hoop_detection_clusters(hoops: pd.DataFrame, frame_w: int) -> List[pd.DataFrame]:
    clusters: List[List[int]] = []
    max_dist = max(55.0, frame_w * 0.085)
    sorted_hoops = hoops.sort_values("confidence", ascending=False, kind="mergesort")
    for idx, row in sorted_hoops.iterrows():
        cx = float(row["cx"])
        cy = float(row["cy"])
        best_cluster = None
        best_dist = None
        for cidx, members in enumerate(clusters):
            member_rows = hoops.loc[members]
            mcx = float(member_rows["cx"].median())
            mcy = float(member_rows["cy"].median())
            dist = float(((cx - mcx) ** 2 + (cy - mcy) ** 2) ** 0.5)
            if dist <= max_dist and (best_dist is None or dist < best_dist):
                best_cluster = cidx
                best_dist = dist
        if best_cluster is None:
            clusters.append([idx])
        else:
            clusters[best_cluster].append(idx)
    return [hoops.loc[members].copy() for members in clusters]


def _iqr(series: pd.Series) -> float:
    return float(series.quantile(0.75) - series.quantile(0.25))


def _distinct_seconds(cluster: pd.DataFrame, fps: Optional[float]) -> int:
    rate = float(fps) if fps and fps > 0 else 30.0
    return int((cluster["frame_index"].astype(float) // rate).nunique())


def _median_box(cluster: pd.DataFrame) -> Dict[str, float]:
    return {k: float(cluster[k].median()) for k in ("x1", "y1", "x2", "y2")}


def _persistent_clusters(
    clusters: List[pd.DataFrame], fps: Optional[float]
) -> List[pd.DataFrame]:
    return [
        c
        for c in clusters
        if len(c) >= MIN_SUPPORT_DETECTIONS and _distinct_seconds(c, fps) >= MIN_DISTINCT_SECONDS
    ]


def _hoop_rows(detections_df: pd.DataFrame) -> pd.DataFrame:
    if (
        detections_df is None
        or detections_df.empty
        or "class_name" not in detections_df.columns
    ):
        return pd.DataFrame()
    return detections_df[
        detections_df["class_name"].str.lower().isin(AUTO_HOOP_CLASSES)
    ].copy()


def several_hoops_in_view(
    detections_df: pd.DataFrame, frame_w: int, fps: Optional[float] = None
) -> bool:
    """
    True when two persistent hoop locations are seen in the same frames.

    One hoop seen by a moving camera also gives several locations, but never at
    the same time.
    """
    hoops = _hoop_rows(detections_df)
    if hoops.empty:
        return False
    frames = [
        set(c["frame_index"].astype(int))
        for c in _persistent_clusters(_hoop_detection_clusters(hoops, frame_w), fps)
    ]
    return any(
        len(a & b) >= MIN_SUPPORT_DETECTIONS
        for i, a in enumerate(frames)
        for b in frames[i + 1 :]
    )


def hoop_arc_votes(
    detections_df: pd.DataFrame, box: Dict[str, float], fps: Optional[float] = None
) -> int:
    """
    How many separate times a ball fell past this rim.

    A vote needs a ball of the right size for the rim, falling, seen above the
    rim and then below it within ``ARC_VOTE_FALL_SEC``. Makes and misses both
    count: either way the shot was aimed at this hoop.
    """
    balls = detections_df[detections_df["class_name"].str.lower() == "ball"]
    rim_w = box["x2"] - box["x1"]
    if balls.empty or rim_w <= 0:
        return 0
    rate = float(fps) if fps and fps > 0 else 30.0
    size = np.minimum(balls["x2"] - balls["x1"], balls["y2"] - balls["y1"]) / rim_w
    center_x = (box["x1"] + box["x2"]) / 2.0
    near = balls[
        size.between(MIN_VOTE_BALL_TO_RIM, MAX_VOTE_BALL_TO_RIM)
        & ((balls["cx"] - center_x).abs() <= ARC_VOTE_REACH_RIM_WIDTHS * rim_w)
        & (balls["cy"] >= box["y1"] - ARC_VOTE_HEIGHT_RIM_WIDTHS * rim_w)
    ].sort_values("frame_index")
    t = near["frame_index"].to_numpy(dtype=float) / rate
    y = near["cy"].to_numpy(dtype=float)

    votes = 0
    last_vote = -np.inf
    for i in np.flatnonzero(y < box["y1"]):
        if t[i] - last_vote < ARC_VOTE_COOLDOWN_SEC:
            continue
        before = (t < t[i]) & (t >= t[i] - ARC_VOTE_LOOKBACK_SEC)
        falling = (y[before] <= y[i] - ARC_VOTE_MIN_FALL_RIM_WIDTHS * rim_w).any()
        after = (t > t[i]) & (t <= t[i] + ARC_VOTE_FALL_SEC)
        if falling and (y[after] > box["y2"]).any():
            votes += 1
            last_vote = t[i]
    return votes


def _arc_vote_winner(
    detections_df: pd.DataFrame, clusters: List[pd.DataFrame], fps: Optional[float]
) -> Tuple[Optional[int], List[int]]:
    """Index of the cluster the arcs clearly agree on (else ``None``), and all votes."""
    votes = [hoop_arc_votes(detections_df, _median_box(c), fps) for c in clusters]
    if not votes:
        return None, votes
    best = int(np.argmax(votes))
    if votes[best] >= MIN_ARC_VOTES and votes[best] >= MIN_ARC_VOTE_SHARE * sum(votes):
        return best, votes
    return None, votes


def evaluate_auto_hoop_selection(
    detections_df: pd.DataFrame,
    pose_df: Optional[pd.DataFrame],
    grouped_attempts,
    frame_w: int,
    frame_h: int,
    fps: Optional[float] = None,
) -> HoopSelection:
    """
    Decide whether automatic hoop detections support one session-level hoop box.

    With several persistent hoops, a clear majority of arc votes picks the hoop;
    votes for a different hoop than the detections favour, without a clear
    majority, reject the estimate. Without votes the detections decide alone.

    Returns a ``HoopSelection`` whose ``box`` is ``None`` unless every evidence
    gate passes. An accepted box is still an unconfirmed automatic estimate and
    is labelled as such (``calibration_status``).
    """
    hoops = _hoop_rows(detections_df)
    total = len(hoops)
    if total == 0:
        return HoopSelection(None, STATUS_NO_DETECTIONS, "no automatic hoop detections")

    clusters = _hoop_detection_clusters(hoops, frame_w)
    clusters.sort(key=len, reverse=True)
    top = clusters[0]
    runner_up = len(clusters[1]) if len(clusters) > 1 else 0
    persistent = _persistent_clusters(clusters, fps)
    winner: Optional[int] = None
    votes: List[int] = []
    if len(persistent) > 1:
        winner, votes = _arc_vote_winner(detections_df, persistent, fps)
        if winner is not None:
            top = persistent[winner]
            runner_up = max(len(c) for c in clusters if c is not top)
    support = len(top)
    share = support / total
    seconds = _distinct_seconds(top, fps)
    width = float(top["width"].median())
    height = float(top["height"].median())
    box = _median_box(top)
    release_points = release_points_from_pose(pose_df, grouped_attempts)
    inside = sum(
        1
        for pt in release_points
        if box["x1"] <= pt["x"] <= box["x2"] and box["y1"] <= pt["y"] <= box["y2"]
    )
    inside_share = inside / len(release_points) if release_points else 0.0
    diagnostics: Dict[str, Any] = {
        "raw_hoop_detections": total,
        "cluster_count": len(clusters),
        "top_cluster_support": support,
        "top_cluster_share": round(share, 4),
        "runner_up_support": runner_up,
        "top_cluster_distinct_seconds": seconds,
        "release_points_checked": len(release_points),
        "release_points_inside_box": inside,
        "candidate_box": {k: round(v, 2) for k, v in box.items()},
        "arc_votes": votes,
        "chosen_by_arc_votes": winner is not None,
    }

    def _reject(reason: str) -> HoopSelection:
        return HoopSelection(None, STATUS_REJECTED, reason, diagnostics)

    if support < MIN_SUPPORT_DETECTIONS:
        return _reject(
            f"automatic rim estimate rejected: only {support} supporting "
            f"detections (need {MIN_SUPPORT_DETECTIONS})"
        )
    if winner is None and votes and max(votes) > 0 and persistent[int(np.argmax(votes))] is not top:
        return _reject(
            "automatic rim estimate rejected: the most detected hoop is not the "
            f"one the ball falls toward (arc votes {votes})"
        )
    if winner is None and share < MIN_SUPPORT_SHARE:
        return _reject(
            "automatic rim estimate rejected: no dominant hoop location "
            f"({len(clusters)} competing clusters, largest holds {share:.0%} of "
            f"{total} detections; need {MIN_SUPPORT_SHARE:.0%})"
        )
    if seconds < MIN_DISTINCT_SECONDS:
        return _reject(
            "automatic rim estimate rejected: detections do not persist "
            f"(seen in {seconds} distinct second(s); need {MIN_DISTINCT_SECONDS})"
        )
    if (
        _iqr(top["cx"]) > MAX_CENTER_IQR_FRACTION * max(width, 1.0)
        or _iqr(top["cy"]) > MAX_CENTER_IQR_FRACTION * max(height, 1.0)
    ):
        return _reject("automatic rim estimate rejected: hoop location is not stable")
    if release_points and inside_share > MAX_RELEASE_POINTS_INSIDE_SHARE:
        return _reject(
            "automatic rim estimate rejected: box covers the shooter's release "
            f"points ({inside} of {len(release_points)})"
        )

    selected = dict(box)
    selected.update(
        {
            "confidence": float(top["confidence"].mean()),
            # Share of all hoop detections that support this box.
            "selection_score": float(share),
            "support_count": float(support),
            "raw_hoop_detections": float(total),
            "calibration_status": CALIBRATION_AUTO_UNCONFIRMED,
        }
    )
    return HoopSelection(
        selected,
        STATUS_ACCEPTED,
        "automatic rim estimate accepted as unconfirmed "
        + (
            f"({max(votes)} of {sum(votes)} ball arcs fall toward it)"
            if winner is not None
            else f"({support} of {total} detections agree)"
        ),
        diagnostics,
    )


def select_detected_hoop_box(
    detections_df: pd.DataFrame,
    pose_df: Optional[pd.DataFrame],
    grouped_attempts,
    frame_w: int,
    frame_h: int,
    fps: Optional[float] = None,
) -> Optional[Dict[str, float]]:
    """Return the accepted automatic hoop box, or ``None`` when unsupported."""
    return evaluate_auto_hoop_selection(
        detections_df, pose_df, grouped_attempts, frame_w, frame_h, fps
    ).box


def resolve_hoop_calibration_status(
    manual_hoop_box: Optional[Dict[str, float]],
    hoop_detection_method: str,
    selection: Optional[HoopSelection],
    user_confirmed: bool = False,
) -> str:
    """
    Label how the hoop used for outcomes was established.

    An automatic or detector hoop becomes ``*_user_confirmed`` only when the
    user explicitly confirmed it for this run (``user_confirmed``). A detector
    hoop has a ``selection`` only when several hoops were in view.
    """
    if manual_hoop_box is not None:
        return CALIBRATION_MANUAL
    method = hoop_detection_method or "none"
    if "auto_rim_fallback" in method:
        if selection is not None and selection.box is not None:
            return CALIBRATION_AUTO_CONFIRMED if user_confirmed else CALIBRATION_AUTO_UNCONFIRMED
        return CALIBRATION_AUTO_REJECTED
    if method == "none":
        return CALIBRATION_NONE
    if selection is not None and selection.box is None:
        return CALIBRATION_AUTO_REJECTED
    return CALIBRATION_DETECTOR_CONFIRMED if user_confirmed else CALIBRATION_DETECTOR_UNCONFIRMED


def hoop_review_fingerprint(
    video_id: Optional[str],
    hoop_detection_method: str,
    hoop_box: Optional[Dict[str, float]],
) -> Dict[str, object]:
    """
    Identify exactly what the user reviewed: the video and the hoop estimate.

    A confirmation is only meaningful for this pair, so it is compared against
    the fingerprint of the run the user actually looked at.
    """
    box = None
    if hoop_box is not None:
        box = [int(round(float(hoop_box[k]))) for k in ("x1", "y1", "x2", "y2")]
    return {
        "video_id": video_id,
        "hoop_detection_method": hoop_detection_method or "none",
        "box": box,
    }


STALE_CONFIRMATION_REASON = (
    "hoop confirmation does not apply to this video or hoop configuration; "
    "it was given for a different review. Review the new overlay, confirm it, "
    "and run again"
)


def confirmation_applies(
    reviewed: Optional[Dict[str, object]],
    current: Dict[str, object],
    box_tolerance_px: int = 2,
) -> bool:
    """True only when the confirmed review matches the current video and hoop."""
    if not reviewed or not current:
        return False
    if reviewed.get("video_id") is None or reviewed.get("video_id") != current.get("video_id"):
        return False
    if reviewed.get("hoop_detection_method") != current.get("hoop_detection_method"):
        return False
    rb, cb = reviewed.get("box"), current.get("box")
    if rb is None or cb is None:
        return rb is None and cb is None
    return all(abs(int(a) - int(b)) <= box_tolerance_px for a, b in zip(rb, cb))


def hoop_confirmation_block_reason(calibration_status: str) -> Optional[str]:
    """
    Reason outcomes must stay uncertain because the hoop was never confirmed.

    Only a manual box or an automatic/detector hoop the user explicitly
    confirmed may produce made/missed outcomes.
    """
    if calibration_status in (CALIBRATION_AUTO_UNCONFIRMED, CALIBRATION_DETECTOR_UNCONFIRMED):
        return (
            "automatic hoop calibration not confirmed by user; review the hoop "
            "overlay, then confirm it or enter a manual hoop box"
        )
    return None


def detections_for_outcome_with_selected_hoop(
    detections_df: pd.DataFrame,
    selected_hoop_box: Optional[Dict[str, float]],
    grouped_attempts,
    fps: float,
    hoop_detection_method: str,
    session_hoop_only: bool = False,
) -> pd.DataFrame:
    """
    Build the detections the outcome logic may use for the hoop.

    With the automatic rim fallback, or when ``session_hoop_only`` is set
    because the model saw several hoops, raw per-frame hoop rows are never passed
    on: they are replaced by the accepted session-level box, or removed
    entirely when no box was accepted (so no hoop is available for outcomes).
    The raw rows stay untouched in ``ball_hoop_detections.csv``.
    """
    if (
        not (session_hoop_only or "auto_rim_fallback" in (hoop_detection_method or ""))
        or detections_df is None
        or detections_df.empty
        or "class_name" not in detections_df.columns
    ):
        return detections_df
    rows = detections_df[
        ~detections_df["class_name"].str.lower().isin(OUTCOME_HOOP_LIKE_CLASSES)
    ].copy()
    if selected_hoop_box is None:
        return rows
    x1 = float(selected_hoop_box["x1"])
    y1 = float(selected_hoop_box["y1"])
    x2 = float(selected_hoop_box["x2"])
    y2 = float(selected_hoop_box["y2"])
    width = x2 - x1
    height = y2 - y1
    conf = min(0.75, max(0.35, float(selected_hoop_box.get("confidence", 0.6))))
    hoop_rows = []
    for attempt in grouped_attempts:
        for fi in (int(attempt.start_frame), int(attempt.peak_frame), int(attempt.end_frame)):
            hoop_rows.append(
                {
                    "frame_index": fi,
                    "time_sec": round(fi / fps if fps > 0 else 0.0, 3),
                    "class_name": "hoop",
                    "confidence": round(conf, 4),
                    "x1": round(x1, 2),
                    "y1": round(y1, 2),
                    "x2": round(x2, 2),
                    "y2": round(y2, 2),
                    "cx": round(x1 + width / 2.0, 2),
                    "cy": round(y1 + height / 2.0, 2),
                    "width": round(width, 2),
                    "height": round(height, 2),
                }
            )
    if hoop_rows:
        rows = pd.concat([rows, pd.DataFrame(hoop_rows)], ignore_index=True)
    return rows
