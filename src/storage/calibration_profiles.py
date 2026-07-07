"""Save and load camera calibration profiles (hoop + rim zones)."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PROFILES_DIR = ROOT / "calibration_profiles"


def _safe_name(name: str) -> str:
    cleaned = re.sub(r"[^\w\-]+", "_", name.strip())
    return cleaned or "profile"


def list_profiles(profiles_dir: Optional[Path] = None) -> List[str]:
    base = Path(profiles_dir or DEFAULT_PROFILES_DIR)
    if not base.exists():
        return []
    return sorted(p.stem for p in base.glob("*.json"))


def save_calibration_profile(
    profile_name: str,
    frame_width: int,
    frame_height: int,
    hoop_box: Dict[str, float],
    rim_zone: Optional[Dict[str, float]] = None,
    profiles_dir: Optional[Path] = None,
) -> Path:
    base = Path(profiles_dir or DEFAULT_PROFILES_DIR)
    base.mkdir(parents=True, exist_ok=True)
    payload: Dict[str, Any] = {
        "profile_name": profile_name,
        "frame_width": int(frame_width),
        "frame_height": int(frame_height),
        "hoop_box": {k: float(v) for k, v in hoop_box.items() if k in ("x1", "y1", "x2", "y2")},
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    if rim_zone is not None:
        payload["rim_zone"] = {
            k: float(v) for k, v in rim_zone.items() if k in ("x1", "y1", "x2", "y2")
        }
    path = base / f"{_safe_name(profile_name)}.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def load_calibration_profile(
    profile_name: str,
    profiles_dir: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    base = Path(profiles_dir or DEFAULT_PROFILES_DIR)
    path = base / f"{_safe_name(profile_name)}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
