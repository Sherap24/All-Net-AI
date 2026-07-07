"""Safe scalar coercion for pandas/numpy values used in boolean checks."""

from __future__ import annotations

from typing import Any, List, Optional

import numpy as np
import pandas as pd


def _unwrap_scalar(value: Any) -> Any:
    """Reduce numpy/pandas containers to a single Python scalar when possible."""
    if isinstance(value, (np.ndarray, pd.Series)):
        if value.size == 0:
            return None
        if value.size > 1:
            return None
        return value.item()
    return value


def is_missing(value: Any) -> bool:
    """Return True for None or scalar NA; never evaluates arrays in boolean context."""
    if value is None:
        return True
    value = _unwrap_scalar(value)
    if value is None:
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def as_float(value: Any) -> Optional[float]:
    """Coerce a scalar to float, or return None when missing/non-scalar."""
    if is_missing(value):
        return None
    value = _unwrap_scalar(value)
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def as_bool_flag(value: Any) -> bool:
    """Interpret 0/1-style flags from track/outcome rows."""
    num = as_float(value)
    return num is not None and int(num) == 1


def xyxy_coords(box: Any) -> Optional[List[float]]:
    """Extract [x1, y1, x2, y2] from an Ultralytics box without array truthiness bugs."""
    if not hasattr(box, "xyxy"):
        return None
    raw = box.xyxy[0]
    if hasattr(raw, "tolist"):
        coords = raw.tolist()
    elif isinstance(raw, (list, tuple)):
        coords = list(raw)
    else:
        return None
    if len(coords) < 4:
        return None
    return [float(coords[0]), float(coords[1]), float(coords[2]), float(coords[3])]


def is_finite_number(value: Any) -> bool:
    """True when value is a finite scalar float."""
    num = as_float(value)
    return num is not None and np.isfinite(num)
