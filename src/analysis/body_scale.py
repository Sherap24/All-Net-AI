"""Body-scale helpers: express pixel thresholds relative to torso length.

Torso length is the distance from shoulder-midpoint to hip-midpoint in image
pixels. A threshold written as ``N px at the reference torso`` becomes
``N * torso / REFERENCE_TORSO_PX`` for a player of a different size, and is
unchanged when the torso equals the reference.
"""

from __future__ import annotations

import math
from typing import Optional, Tuple

# Roughly the median torso length (23-47 px) of the bundled sample footage, which
# is where the legacy pixel thresholds were set.
REFERENCE_TORSO_PX = 40.0
# Below this the landmarks are too close together to be a usable scale.
MIN_TORSO_PX = 5.0

BASIS_TORSO_SCALED = "torso_scaled"
BASIS_PX_FALLBACK = "px_fallback"

Point = Tuple[float, float]


def torso_length_px(
    left_shoulder: Point, right_shoulder: Point, left_hip: Point, right_hip: Point
) -> Optional[float]:
    """Shoulder-mid to hip-mid distance, or None when it is not a usable scale."""
    sx = (left_shoulder[0] + right_shoulder[0]) / 2.0
    sy = (left_shoulder[1] + right_shoulder[1]) / 2.0
    hx = (left_hip[0] + right_hip[0]) / 2.0
    hy = (left_hip[1] + right_hip[1]) / 2.0
    length = math.hypot(sx - hx, sy - hy)
    if not math.isfinite(length) or length < MIN_TORSO_PX:
        return None
    return length


def scale_px(px_at_reference: float, torso_px: Optional[float]) -> Tuple[float, str]:
    """Scale a reference-size pixel threshold to this player; return (value, basis).

    Falls back to the unscaled pixel value, labelled ``px_fallback``, only when
    no torso length is available.
    """
    if torso_px is None or torso_px < MIN_TORSO_PX:
        return float(px_at_reference), BASIS_PX_FALLBACK
    return float(px_at_reference) * float(torso_px) / REFERENCE_TORSO_PX, BASIS_TORSO_SCALED
