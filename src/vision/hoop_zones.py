"""Derive and resolve hoop / rim-scoring zones."""

from __future__ import annotations

from typing import Dict, Optional, Tuple

import numpy as np

RIM_ZONE_TOLERANCE_PX = 10.0
BALL_LOWER_OFFSET_PX = 8.0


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
) -> Optional[Dict[str, float]]:
    """Use manual rim zone when provided; otherwise derive from hoop box."""
    if manual_rim_zone is not None:
        return _zone_dict(
            manual_rim_zone["x1"],
            manual_rim_zone["y1"],
            manual_rim_zone["x2"],
            manual_rim_zone["y2"],
        )
    if hoop_box is None:
        return None
    return derive_rim_scoring_zone(hoop_box)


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
