"""Derive and resolve hoop / rim-scoring zones."""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

import numpy as np

RIM_ZONE_TOLERANCE_PX = 10.0
BALL_LOWER_OFFSET_PX = 8.0

HOOP_BOX_KIND_HOOP = "hoop"
HOOP_BOX_KIND_RIM = "rim"
# What the pipeline's confirmed box is. The app asks the user to draw the box
# on the rim ("Is this the rim?"), and the detector's rim class boxes the rim
# itself, so the box's ends are the rim's ends.
PIPELINE_HOOP_BOX_KIND = HOOP_BOX_KIND_RIM

# How the horizontal scoring tests are derived from the rim span.
SPAN_MODE_BALL_DIAMETERS = "ball_diameters"
SPAN_MODE_LEGACY_PX = "legacy_zone_px_tolerance"
DEFAULT_SPAN_MODE = SPAN_MODE_BALL_DIAMETERS

# A made call needs the ball centre at least this many ball diameters inside
# each end of the rim span. The span is never widened beyond the rim's ends.
SCORING_SPAN_SHRINK_BALL_DIAMETERS = 0.25
# A ball (size 7) is about 0.24 m and the rim's inner diameter 0.457 m, so a ball
# at the rim's depth is about half the rim width. Used only when no usable ball
# size was observed near the rim.
EXPECTED_BALL_TO_RIM_RATIO = 0.52
# Observed ball sizes outside this fraction of the rim width are treated as
# unusable (false detections, blur, a ball far from the rim's depth).
MIN_PLAUSIBLE_BALL_TO_RIM_RATIO = 0.15
MAX_PLAUSIBLE_BALL_TO_RIM_RATIO = 1.0
# Keeps the shrunk span non-empty for any ball size.
MAX_SHRINK_FRACTION_PER_SIDE = 0.35


def derive_rim_scoring_zone(hoop_box: Dict[str, float]) -> Dict[str, float]:
    """
    Build a tighter, higher inner rim/scoring zone from the broad hoop box.

    Default derivation sits in the upper-center opening (rim opening), not the
    full lower backboard area.
    """
    x1 = float(hoop_box["x1"])
    y1 = float(hoop_box["y1"])
    x2 = float(hoop_box["x2"])
    y2 = float(hoop_box["y2"])
    w = x2 - x1
    h = y2 - y1

    inset_x = w * 0.28
    inset_top = h * 0.22
    zone_height = h * 0.42

    rx1 = x1 + inset_x
    ry1 = y1 + inset_top
    rx2 = x2 - inset_x
    ry2 = min(y2 - h * 0.08, ry1 + zone_height)

    return _zone_dict(rx1, ry1, rx2, ry2)


def resolve_rim_scoring_zone(
    hoop_box: Optional[Dict[str, float]],
    manual_rim_zone: Optional[Dict[str, float]] = None,
    hoop_box_kind: str = HOOP_BOX_KIND_HOOP,
) -> Optional[Dict[str, float]]:
    """
    Use the manual rim zone when provided; otherwise build it from the box.

    ``hoop_box_kind="hoop"`` (default) treats the box as a broad hoop region and
    derives the inner zone. ``"rim"`` treats the box itself as the rim: its
    left/right ends are the rim span and its top edge is the rim-top line. A
    manual rim zone is always a rim box.
    """
    if hoop_box_kind not in (HOOP_BOX_KIND_HOOP, HOOP_BOX_KIND_RIM):
        raise ValueError(f"unknown hoop_box_kind: {hoop_box_kind!r}")
    if manual_rim_zone is not None:
        return _zone_dict(
            manual_rim_zone["x1"],
            manual_rim_zone["y1"],
            manual_rim_zone["x2"],
            manual_rim_zone["y2"],
        )
    if hoop_box is None:
        return None
    if hoop_box_kind == HOOP_BOX_KIND_RIM:
        return _zone_dict(hoop_box["x1"], hoop_box["y1"], hoop_box["x2"], hoop_box["y2"])
    return derive_rim_scoring_zone(hoop_box)


def scoring_span(
    zone: Dict[str, float],
    ball_diameter_px: Optional[float] = None,
    mode: str = DEFAULT_SPAN_MODE,
) -> Dict[str, Any]:
    """
    Horizontal bounds for the made-basket tests, from the rim span (zone ends).

    ``made_x1/made_x2``: where the ball centre must cross the rim-top line. In
    ``ball_diameters`` mode this is the rim span shrunk by
    ``SCORING_SPAN_SHRINK_BALL_DIAMETERS`` ball diameters per side.
    ``exit_x1/exit_x2``: where the ball centre must be after passing below the
    rim; the rim's own ends. Neither is ever wider than the rim span in this
    mode. ``legacy_zone_px_tolerance`` reproduces the earlier fixed +/-10 px
    widening for comparison.
    """
    x1, x2 = float(zone["x1"]), float(zone["x2"])
    width = x2 - x1
    if mode == SPAN_MODE_LEGACY_PX:
        lo, hi = x1 - RIM_ZONE_TOLERANCE_PX, x2 + RIM_ZONE_TOLERANCE_PX
        return {
            "mode": mode,
            "made_x1": lo,
            "made_x2": hi,
            "exit_x1": lo,
            "exit_x2": hi,
            "ball_diameter_px": ball_diameter_px,
            "ball_diameter_source": "legacy_px",
        }
    if mode != SPAN_MODE_BALL_DIAMETERS:
        raise ValueError(f"unknown scoring span mode: {mode!r}")

    usable = (
        ball_diameter_px is not None
        and np.isfinite(ball_diameter_px)
        and MIN_PLAUSIBLE_BALL_TO_RIM_RATIO * width
        <= ball_diameter_px
        <= MAX_PLAUSIBLE_BALL_TO_RIM_RATIO * width
    )
    if usable:
        diameter, source = float(ball_diameter_px), "observed_detections"
    else:
        diameter, source = width * EXPECTED_BALL_TO_RIM_RATIO, "expected_rim_ratio"
    shrink = min(
        SCORING_SPAN_SHRINK_BALL_DIAMETERS * diameter, MAX_SHRINK_FRACTION_PER_SIDE * width
    )
    return {
        "mode": mode,
        "made_x1": x1 + shrink,
        "made_x2": x2 - shrink,
        "exit_x1": x1,
        "exit_x2": x2,
        "ball_diameter_px": diameter,
        "ball_diameter_source": source,
    }


def _zone_dict(x1: float, y1: float, x2: float, y2: float) -> Dict[str, float]:
    return {
        "x1": float(x1),
        "y1": float(y1),
        "x2": float(x2),
        "y2": float(y2),
        "cx": (x1 + x2) / 2.0,
        "cy": (y1 + y2) / 2.0,
        "width": x2 - x1,
        "height": y2 - y1,
    }


def hoop_box_with_centers(hoop_box: Dict[str, float]) -> Dict[str, float]:
    box = dict(hoop_box)
    box.setdefault("cx", (box["x1"] + box["x2"]) / 2.0)
    box.setdefault("cy", (box["y1"] + box["y2"]) / 2.0)
    return box


def in_zone(cx: float, cy: float, zone: Dict[str, float], tolerance: float = 0.0) -> bool:
    return (
        zone["x1"] - tolerance <= cx <= zone["x2"] + tolerance
        and zone["y1"] - tolerance <= cy <= zone["y2"] + tolerance
    )


def ball_crosses_scoring_zone(
    cx: float,
    cy: float,
    zone: Dict[str, float],
    tolerance: float = RIM_ZONE_TOLERANCE_PX,
) -> bool:
    """True when ball center or estimated lower edge crosses the scoring zone."""
    lower_y = cy + BALL_LOWER_OFFSET_PX
    return in_zone(cx, cy, zone, tolerance) or in_zone(cx, lower_y, zone, tolerance)


def point_to_segment_distance(
    px: float,
    py: float,
    ax: float,
    ay: float,
    bx: float,
    by: float,
) -> float:
    abx, aby = bx - ax, by - ay
    apx, apy = px - ax, py - ay
    ab_len_sq = abx * abx + aby * aby
    if ab_len_sq < 1e-6:
        return float(np.hypot(px - ax, py - ay))
    t = max(0.0, min(1.0, (apx * abx + apy * aby) / ab_len_sq))
    proj_x = ax + t * abx
    proj_y = ay + t * aby
    return float(np.hypot(px - proj_x, py - proj_y))


def in_release_corridor(
    cx: float,
    cy: float,
    release_pt: Tuple[float, float],
    rim_center: Tuple[float, float],
    half_width: float,
) -> Tuple[bool, float]:
    """True if point is within half_width pixels of release→rim segment."""
    dist = point_to_segment_distance(
        cx, cy, release_pt[0], release_pt[1], rim_center[0], rim_center[1]
    )
    return dist <= half_width, dist


def corridor_half_width(hoop_box: Dict[str, float]) -> float:
    w = hoop_box["x2"] - hoop_box["x1"]
    h = hoop_box["y2"] - hoop_box["y1"]
    return max(55.0, min(140.0, (w + h) * 0.55))
