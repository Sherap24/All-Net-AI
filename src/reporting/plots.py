"""Generate movement path visualization."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from src.analysis.movement_tracker import PathPoint


def plot_movement_path(
    points: List[PathPoint],
    output_path: Path,
    frame_size: Optional[Tuple[int, int]] = None,
) -> Path:
    """Save top-down style movement path (image x/y coordinates)."""
    fig, ax = plt.subplots(figsize=(8, 6))

    if not points:
        ax.text(0.5, 0.5, "No body-center path recorded", ha="center", va="center")
        ax.set_title("Movement Path")
    else:
        xs = [p.x for p in points]
        ys = [p.y for p in points]
        ax.plot(xs, ys, color="#1f77b4", linewidth=1.5, alpha=0.8)
        ax.scatter(xs[0], ys[0], color="green", s=80, label="Start", zorder=5)
        ax.scatter(xs[-1], ys[-1], color="red", s=80, label="End", zorder=5)
        ax.set_title("Body Center Movement Path (hip midpoint)")
        ax.set_xlabel("X (pixels)")
        ax.set_ylabel("Y (pixels)")
        ax.invert_yaxis()  # match image coordinates (y down)
        ax.legend()
        ax.grid(True, alpha=0.3)
        ax.set_aspect("equal", adjustable="datalim")

    if frame_size:
        w, h = frame_size
        ax.set_xlim(0, w)
        ax.set_ylim(h, 0)

    fig.tight_layout()
    output_path = Path(output_path)
    fig.savefig(output_path, dpi=120)
    plt.close(fig)
    return output_path
