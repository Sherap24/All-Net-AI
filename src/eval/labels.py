"""Ground-truth attempt labels: schema, validation, and file IO.

Layout (repository root):

    labels/
        splits.json                     session ids per split + frozen flag
        <session_id>/
            meta.json                   video identity + pipeline_session_dir mapping
            attempts.csv                one row per labeled event (LABEL_COLUMNS)

Only rows with ``label_source == "manual_label"`` are ground truth. Missing
values are kept as NaN on load; nothing is filled with 0.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

LABEL_COLUMNS = [
    "attempt_id",
    "video_file",
    "video_sha256",
    "release_frame",
    "rim_cross_frame",
    "release_time_s",
    "rim_cross_time_s",
    "is_attempt",
    "outcome_label",
    "shot_type",
    "net_present",
    "camera_position",
    "orientation",
    "fps",
    "labeler",
    "label_source",
    "notes",
]

OUTCOME_LABELS = ("make", "miss", "not_determinable")
SHOT_TYPES = ("swish", "rim_in", "bank", "rim_out", "airball", "blocked", "unknown")
CAMERA_POSITIONS = ("side", "wing", "behind_shooter", "baseline", "front", "elevated", "other")
ORIENTATIONS = ("landscape", "portrait")
LABEL_SOURCES = ("manual_label",)
SPLIT_NAMES = ("train", "val", "test")

# Shot types that contradict the outcome. "bank" and "unknown" fit either.
SHOT_TYPES_IMPOSSIBLE_FOR = {
    "make": {"airball", "rim_out", "blocked"},
    "miss": {"swish", "rim_in"},
}

FRAME_COLUMNS = ("release_frame", "rim_cross_frame")
TIME_COLUMNS = ("release_time_s", "rim_cross_time_s")
STRING_COLUMNS = (
    "video_file",
    "video_sha256",
    "outcome_label",
    "shot_type",
    "camera_position",
    "orientation",
    "labeler",
    "label_source",
    "notes",
)

ATTEMPTS_FILENAME = "attempts.csv"
META_FILENAME = "meta.json"
SPLITS_FILENAME = "splits.json"

_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]*$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class LabelValidationError(ValueError):
    """Raised when a label file breaks the schema; ``errors`` lists every problem."""

    def __init__(self, errors: List[str], source: str = "labels"):
        self.errors = list(errors)
        self.source = source
        super().__init__(f"{source}: " + "; ".join(self.errors))


def validate_session_id(session_id: str) -> str:
    if not isinstance(session_id, str) or not _SESSION_ID_RE.match(session_id):
        raise ValueError(
            f"invalid session id {session_id!r}: use letters, digits, '_' or '-'"
        )
    return session_id


def attempts_path(labels_root: Path, session_id: str) -> Path:
    return Path(labels_root) / validate_session_id(session_id) / ATTEMPTS_FILENAME


def meta_path(labels_root: Path, session_id: str) -> Path:
    return Path(labels_root) / validate_session_id(session_id) / META_FILENAME


def splits_path(labels_root: Path) -> Path:
    return Path(labels_root) / SPLITS_FILENAME


def sha256_file(path: Path, chunk_size: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(chunk_size), b""):
            h.update(block)
    return h.hexdigest()


def empty_labels_frame() -> pd.DataFrame:
    return normalize_labels(pd.DataFrame(columns=LABEL_COLUMNS))


# --------------------------------------------------------------------------
# Parsing helpers: blank -> NaN, never 0
# --------------------------------------------------------------------------

def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    if value is pd.NA:
        return True
    return isinstance(value, str) and value.strip() == ""


def _parse_number(value: Any, column: str, row_label: str, errors: List[str]) -> float:
    if _is_blank(value):
        return np.nan
    try:
        out = float(str(value).strip()) if isinstance(value, str) else float(value)
    except (TypeError, ValueError):
        errors.append(f"{row_label}: {column}={value!r} is not a number")
        return np.nan
    if not math.isfinite(out):
        errors.append(f"{row_label}: {column}={value!r} is not finite")
        return np.nan
    return out


def _parse_flag(value: Any, column: str, row_label: str, errors: List[str]) -> float:
    num = _parse_number(value, column, row_label, errors)
    if not math.isnan(num) and num not in (0.0, 1.0):
        errors.append(f"{row_label}: {column} must be 1 or 0, got {value!r}")
        return np.nan
    return num


def _parse_text(value: Any) -> Any:
    if _is_blank(value):
        return np.nan
    return str(value).strip()


def normalize_labels(raw: pd.DataFrame) -> pd.DataFrame:
    """Coerce a raw label table to the canonical dtypes without validating it.

    Unknown columns are dropped, missing columns are added as NaN. Numeric
    values that cannot be parsed stay NaN here; ``validate_labels`` reports them.
    """
    errors: List[str] = []
    rows = []
    for i, rec in enumerate(raw.to_dict("records")):
        label = f"row {i + 1}"
        row: Dict[str, Any] = {}
        for col in LABEL_COLUMNS:
            val = rec.get(col, np.nan)
            if col in STRING_COLUMNS:
                row[col] = _parse_text(val)
            elif col in ("is_attempt", "net_present"):
                row[col] = _parse_flag(val, col, label, errors)
            else:
                row[col] = _parse_number(val, col, label, errors)
        rows.append(row)
    df = pd.DataFrame(rows, columns=LABEL_COLUMNS)
    for col in LABEL_COLUMNS:
        if col in STRING_COLUMNS:
            df[col] = df[col].astype(object)
        else:
            df[col] = pd.to_numeric(df[col], errors="coerce").astype(float)
    df.attrs["parse_errors"] = errors
    return df


def _fill_frame_time_pair(df: pd.DataFrame, frame_col: str, time_col: str, errors: List[str]) -> None:
    """Derive the missing half of (frame, time) from fps; check consistency when both exist."""
    for idx in df.index:
        fps = df.at[idx, "fps"]
        frame = df.at[idx, frame_col]
        t = df.at[idx, time_col]
        if not (isinstance(fps, float) and fps > 0):
            continue
        if not math.isnan(frame) and math.isnan(t):
            df.at[idx, time_col] = frame / fps
        elif math.isnan(frame) and not math.isnan(t):
            df.at[idx, frame_col] = float(round(t * fps))
        elif not math.isnan(frame) and not math.isnan(t):
            if abs(t - frame / fps) > 1.0 / fps + 1e-9:
                errors.append(
                    f"attempt_id={df.at[idx, 'attempt_id']}: {time_col}={t} disagrees with "
                    f"{frame_col}={frame} at fps={fps} by more than one frame"
                )


def validate_labels(df: pd.DataFrame, source: str = "labels") -> pd.DataFrame:
    """Validate a normalized label table; return it with derived times filled.

    Raises ``LabelValidationError`` listing every problem found.
    """
    errors: List[str] = list(df.attrs.get("parse_errors", []))
    df = df.copy()
    if df.empty:
        if errors:
            raise LabelValidationError(errors, source)
        return df

    ids = df["attempt_id"]
    for i, v in enumerate(ids):
        if math.isnan(v) or v != int(v) or v < 1:
            errors.append(f"row {i + 1}: attempt_id must be a positive integer, got {v}")
    dupes = ids[ids.duplicated(keep=False) & ids.notna()].unique()
    if len(dupes):
        errors.append(f"duplicate attempt_id values: {sorted(int(d) for d in dupes)}")

    for col in ("video_file", "labeler", "label_source"):
        missing = df[col].isna()
        if missing.any():
            errors.append(f"{col} is required (missing in {int(missing.sum())} row(s))")
    if df["video_file"].nunique(dropna=True) > 1:
        errors.append("one attempts.csv must describe exactly one video_file")
    shas = df["video_sha256"].dropna().unique()
    if len(shas) > 1:
        errors.append("one attempts.csv must describe exactly one video_sha256")
    for sha in shas:
        if not _SHA256_RE.match(str(sha)):
            errors.append(f"video_sha256 {sha!r} is not a lowercase 64-char hex digest")

    fps = df["fps"]
    if fps.isna().any() or (fps <= 0).any():
        errors.append("fps is required and must be > 0 in every row")
    elif fps.nunique() > 1:
        errors.append(f"fps differs between rows: {sorted(fps.unique())}")

    enum_checks = (
        ("outcome_label", OUTCOME_LABELS),
        ("shot_type", SHOT_TYPES),
        ("camera_position", CAMERA_POSITIONS),
        ("orientation", ORIENTATIONS),
        ("label_source", LABEL_SOURCES),
    )
    for col, allowed in enum_checks:
        bad = df[col].dropna()
        bad = bad[~bad.isin(allowed)]
        for v in bad.unique():
            errors.append(f"{col}={v!r} not in {list(allowed)}")

    for idx, row in df.iterrows():
        rid = row["attempt_id"]
        tag = f"attempt_id={int(rid) if not math.isnan(rid) else '?'}"
        if math.isnan(row["is_attempt"]):
            errors.append(f"{tag}: is_attempt is required (1 or 0)")
        elif row["is_attempt"] == 1:
            if _is_blank(row["outcome_label"]):
                errors.append(f"{tag}: outcome_label is required when is_attempt=1")
        elif row["outcome_label"] in ("make", "miss"):
            errors.append(f"{tag}: is_attempt=0 cannot have outcome_label={row['outcome_label']}")
        outcome, shot_type = row["outcome_label"], row["shot_type"]
        if outcome in SHOT_TYPES_IMPOSSIBLE_FOR and shot_type in SHOT_TYPES_IMPOSSIBLE_FOR[outcome]:
            errors.append(f"{tag}: shot_type={shot_type} contradicts outcome_label={outcome}")
        for col in FRAME_COLUMNS:
            v = row[col]
            if not math.isnan(v) and (v < 0 or v != int(v)):
                errors.append(f"{tag}: {col} must be a non-negative integer, got {v}")
        for col in TIME_COLUMNS:
            v = row[col]
            if not math.isnan(v) and v < 0:
                errors.append(f"{tag}: {col} must be >= 0, got {v}")
        has_anchor = any(not math.isnan(row[c]) for c in FRAME_COLUMNS + TIME_COLUMNS)
        if not has_anchor:
            errors.append(f"{tag}: needs release_frame or rim_cross_frame (or their times)")

    both = df["release_frame"].notna() & df["rim_cross_frame"].notna()
    for rid in df.loc[both & (df["rim_cross_frame"] < df["release_frame"]), "attempt_id"]:
        errors.append(f"attempt_id={int(rid)}: rim_cross_frame is before release_frame")
    if not errors:
        _fill_frame_time_pair(df, "release_frame", "release_time_s", errors)
        _fill_frame_time_pair(df, "rim_cross_frame", "rim_cross_time_s", errors)

    if errors:
        raise LabelValidationError(errors, source)
    df["attempt_id"] = df["attempt_id"].astype(int)
    df["is_attempt"] = df["is_attempt"].astype(int)
    return df.sort_values("attempt_id").reset_index(drop=True)


def load_attempt_labels(path: Path) -> pd.DataFrame:
    """Read and validate one ``attempts.csv``. Blank cells load as NaN."""
    path = Path(path)
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing_cols = [c for c in LABEL_COLUMNS if c not in raw.columns]
    if missing_cols:
        raise LabelValidationError([f"missing columns: {missing_cols}"], str(path))
    return validate_labels(normalize_labels(raw), source=str(path))


def save_attempt_labels(df: pd.DataFrame, path: Path) -> pd.DataFrame:
    """Validate then write labels in canonical column order. Returns the saved table."""
    path = Path(path)
    clean = validate_labels(normalize_labels(df), source=str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    out = clean[LABEL_COLUMNS].copy()
    for col in FRAME_COLUMNS + ("net_present",):
        out[col] = out[col].map(lambda v: "" if math.isnan(v) else str(int(v)))
    tmp = path.with_suffix(".csv.tmp")
    out.to_csv(tmp, index=False, na_rep="")
    tmp.replace(path)
    return clean


def next_attempt_id(df: pd.DataFrame) -> int:
    if df is None or df.empty or df["attempt_id"].dropna().empty:
        return 1
    return int(pd.to_numeric(df["attempt_id"], errors="coerce").max()) + 1


# --------------------------------------------------------------------------
# Session meta: explicit mapping from a labeled session to pipeline output
# --------------------------------------------------------------------------

def new_session_meta(
    session_id: str,
    video_file: str,
    video_sha256: Optional[str],
    fps: Optional[float],
    frame_count: Optional[int],
    width: Optional[int],
    height: Optional[int],
) -> Dict[str, Any]:
    return {
        "session_id": validate_session_id(session_id),
        "video_file": video_file,
        "video_sha256": video_sha256,
        "fps": fps,
        "frame_count": frame_count,
        "width": width,
        "height": height,
        "pipeline_session_dir": None,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "notes": "",
    }


def load_session_meta(labels_root: Path, session_id: str) -> Dict[str, Any]:
    path = meta_path(labels_root, session_id)
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        meta = json.load(f)
    if meta.get("session_id") not in (None, session_id):
        raise ValueError(f"{path}: session_id {meta.get('session_id')!r} != folder {session_id!r}")
    return meta


def save_session_meta(labels_root: Path, session_id: str, meta: Dict[str, Any]) -> Path:
    path = meta_path(labels_root, session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    return path


def resolve_repo_path(value: Optional[str], labels_root: Path) -> Optional[Path]:
    """Absolute paths stay as-is; relative paths are relative to the labels root's parent."""
    if not value:
        return None
    p = Path(value)
    return p if p.is_absolute() else (Path(labels_root).resolve().parent / p)


def list_labeled_sessions(labels_root: Path) -> List[str]:
    root = Path(labels_root)
    if not root.exists():
        return []
    return sorted(
        p.name for p in root.iterdir()
        if p.is_dir() and _SESSION_ID_RE.match(p.name) and (p / ATTEMPTS_FILENAME).exists()
    )


# --------------------------------------------------------------------------
# Splits
# --------------------------------------------------------------------------

def empty_splits() -> Dict[str, Any]:
    return {
        "version": 1,
        "frozen": False,
        "frozen_at": None,
        "note": (
            "Session-level splits. When frozen is true the test list is locked: "
            "no session may enter or leave test. Freeze before tuning any threshold."
        ),
        "splits": {name: [] for name in SPLIT_NAMES},
    }


def validate_splits(splits: Dict[str, Any], source: str = "splits.json") -> Dict[str, Any]:
    errors: List[str] = []
    parts = splits.get("splits")
    if not isinstance(parts, dict):
        raise LabelValidationError(["'splits' must be an object"], source)
    for name in parts:
        if name not in SPLIT_NAMES:
            errors.append(f"unknown split {name!r}")
    seen: Dict[str, str] = {}
    for name in SPLIT_NAMES:
        members = parts.get(name, [])
        if not isinstance(members, list):
            errors.append(f"split {name!r} must be a list")
            continue
        for sid in members:
            try:
                validate_session_id(sid)
            except ValueError as exc:
                errors.append(str(exc))
                continue
            if sid in seen:
                errors.append(f"session {sid!r} is in both {seen[sid]!r} and {name!r}")
            seen[sid] = name
    if not isinstance(splits.get("frozen"), bool):
        errors.append("'frozen' must be true or false")
    if errors:
        raise LabelValidationError(errors, source)
    out = dict(splits)
    out["splits"] = {name: list(parts.get(name, [])) for name in SPLIT_NAMES}
    return out


def load_splits(labels_root: Path) -> Dict[str, Any]:
    path = splits_path(labels_root)
    if not path.exists():
        return empty_splits()
    with open(path, encoding="utf-8") as f:
        return validate_splits(json.load(f), str(path))


def save_splits(labels_root: Path, splits: Dict[str, Any]) -> Path:
    path = splits_path(labels_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = validate_splits(splits, str(path))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(clean, f, indent=2)
    return path


def split_of(splits: Dict[str, Any], session_id: str) -> Optional[str]:
    for name, members in splits["splits"].items():
        if session_id in members:
            return name
    return None


def assign_split(splits: Dict[str, Any], session_id: str, split: str) -> Dict[str, Any]:
    """Return a copy with ``session_id`` moved to ``split``; refuses to touch a frozen test set."""
    validate_session_id(session_id)
    if split not in SPLIT_NAMES:
        raise ValueError(f"split must be one of {SPLIT_NAMES}")
    current = split_of(splits, session_id)
    if splits.get("frozen") and "test" in (current, split) and current != split:
        raise ValueError("test split is frozen; sessions cannot enter or leave it")
    out = validate_splits(splits)
    for name in SPLIT_NAMES:
        out["splits"][name] = [s for s in out["splits"][name] if s != session_id]
    out["splits"][split].append(session_id)
    out["splits"][split].sort()
    return out


def freeze_splits(splits: Dict[str, Any]) -> Dict[str, Any]:
    out = validate_splits(splits)
    if not out["splits"]["test"]:
        raise ValueError("refusing to freeze an empty test split")
    out["frozen"] = True
    out["frozen_at"] = out.get("frozen_at") or datetime.now(timezone.utc).isoformat(timespec="seconds")
    return out
