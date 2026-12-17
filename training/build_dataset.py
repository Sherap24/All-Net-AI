"""Build the merged basketball / rim / backboard COCO dataset for RF-DETR training.

Pipeline
--------
1. Download each chosen Roboflow Universe dataset in COCO format (API key from the
   ``ROBOFLOW_API_KEY`` environment variable), or read an already-downloaded export
   with ``--local-source NAME=PATH``.
2. Remap heterogeneous class names to the canonical classes (see ``CLASS_ALIASES``
   and ``DROP_CLASSES``; the same table is printed by ``--dry-run``).
3. Optionally add owner-labelled frames from COCO JSON files exported by CVAT or
   Label Studio (``--owner-dir``). Owner sessions listed in ``--holdout-sessions``
   only ever go to ``test``.
4. Drop near-identical images with a 64-bit difference hash (dHash).
5. Split by *group* (source video / owner session), never by individual frame,
   so adjacent frames cannot leak between train, valid and test.
6. Write ``<out>/{train,valid,test}/_annotations.coco.json`` plus images (the
   layout RF-DETR's default ``dataset_file="roboflow"`` loader expects), a
   ``manifest.csv`` (source, original image id, split, group, session) for
   leakage checks, ``dropped_images.csv``, ``class_mapping_report.csv``,
   ``build_report.json`` and ``ATTRIBUTION.txt``.

Examples
--------
    python training/build_dataset.py --dry-run
    python training/build_dataset.py --out data/bb_merged --max-images 400
    python training/build_dataset.py --out data/bb_merged \
        --override basketball_and_rim=my-ws/basketball-and-rim-abc12/1 \
        --owner-dir labels/owner_coco --holdout-sessions court1_2026_12_20,park_2027_01_03
    python training/build_dataset.py --check-only data/bb_merged

Only the Python standard library, numpy and OpenCV are required; the ``roboflow``
package is needed only when downloading.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
import re
import shutil
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

try:
    import cv2
except ImportError:  # pragma: no cover - reported at runtime when hashing is requested
    cv2 = None

BUILDER_VERSION = "1.0.0"
SPLITS = ("train", "valid", "test")

# Fixed category order. RF-DETR's Roboflow loader remaps category ids to 0..N-1 in id
# order, so keeping this order stable keeps class indices stable across retraining rounds.
CANONICAL_ORDER = ("basketball", "rim", "backboard", "net")
DEFAULT_CLASSES = ("basketball", "rim", "backboard")

# Normalised raw name -> canonical class. Names are normalised by ``normalize_name``.
CLASS_ALIASES: Dict[str, str] = {
    "basketball": "basketball",
    "basketballs": "basketball",
    "basket ball": "basketball",
    "ball": "basketball",
    "balls": "basketball",
    "sports ball": "basketball",
    "sport ball": "basketball",
    "rim": "rim",
    "rims": "rim",
    "ring": "rim",
    "hoop": "rim",  # see --hoop-as: "hoop" boxes may include the net
    "hoops": "rim",
    "basketball hoop": "rim",
    "basket": "rim",
    "backboard": "backboard",
    "back board": "backboard",
    "board": "backboard",
    "net": "net",
    "basketball net": "net",
}
HOOP_LIKE_RAW = {"hoop", "hoops", "basketball hoop", "basket"}

# Known classes that are intentionally discarded (boxes removed, image kept).
DROP_CLASSES = {
    "person",
    "people",
    "player",
    "players",
    "human",
    "shooter",
    "referee",
    "holder",
    "ball holder",
    "scorer",
    "made",
    "make",
    "shoot",
    "shot",
    "shooting",
    "miss",
    "missed",
}

PUBLIC_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


@dataclass(frozen=True)
class SourceSpec:
    name: str
    workspace: str
    project: str
    version: Optional[int]
    url: str
    license: str
    author: str
    declared_images: str
    declared_classes: Tuple[str, ...]
    verified_on: str
    notes: str


# Verified on the Roboflow Universe project pages on 2026-12-16 (see training/DATASETS.txt).
SOURCES: Dict[str, SourceSpec] = {
    "basketball_and_rim": SourceSpec(
        name="basketball_and_rim",
        workspace="basketball-hoop-tsdku",
        project="basketball-and-rim",
        version=None,
        url="https://universe.roboflow.com/basketball-hoop-tsdku/basketball-and-rim",
        license="CC BY 4.0",
        author="Basketball hoop (Roboflow Universe user)",
        declared_images="6.3k (project page)",
        declared_classes=("basketball", "rim"),
        verified_on="2026-12-16",
        notes=(
            "Project page shows 0 generated dataset versions, so it cannot be downloaded directly. "
            "Fork it into your workspace, generate a version, then pass "
            "--override basketball_and_rim=<your-workspace>/<fork-slug>/<version>."
        ),
    ),
    "freddy_basketball_shot": SourceSpec(
        name="freddy_basketball_shot",
        workspace="freddy-xvslo",
        project="basketball-shot-p5j6i",
        version=None,
        url="https://universe.roboflow.com/freddy-xvslo/basketball-shot-p5j6i",
        license="CC BY 4.0",
        author="Freddy (Roboflow Universe user)",
        declared_images="8.7k (project page)",
        declared_classes=("ball", "person", "made", "rim", "shoot"),
        verified_on="2026-12-16",
        notes=(
            "Project page shows 0 generated dataset versions. Fork + generate a version, then pass "
            "--override freddy_basketball_shot=<your-workspace>/<fork-slug>/<version>."
        ),
    ),
    "hooper_detection_v6": SourceSpec(
        name="hooper_detection_v6",
        workspace="hooper-ibdsr",
        project="basketball-detection-v6",
        version=1,
        url="https://universe.roboflow.com/hooper-ibdsr/basketball-detection-v6",
        license="CC BY 4.0",
        author="Hooper (Roboflow Universe user)",
        declared_images="48,110 in version 1 (100% train split, no preprocessing)",
        declared_classes=("ball", "holder", "hoop", "scorer"),
        verified_on="2026-12-16",
        notes=(
            "Version 1 generated 2026-06-11. All images are in the train split, so this builder re-splits "
            "by group. 'hoop' boxes may include the net (--hoop-as)."
        ),
    ),
    "aixcross_rim_backboard": SourceSpec(
        name="aixcross_rim_backboard",
        workspace="aixcross",
        project="rim_and_backboard_detection",
        version=1,
        url="https://universe.roboflow.com/aixcross/rim_and_backboard_detection",
        license="CC BY 4.0",
        author="AIxCross (Roboflow Universe user)",
        declared_images="990 in project; version 1 contains only 64 (1 train / 63 valid)",
        declared_classes=("backboard", "rim"),
        verified_on="2026-12-16",
        notes=(
            "Version 1 is a 64-image 'Roboflow Instant [Eval]' snapshot. To use all 990 images fork the "
            "project, generate a version and pass --override aixcross_rim_backboard=<ws>/<slug>/<version>."
        ),
    ),
}
DEFAULT_SOURCE_ORDER = (
    "basketball_and_rim",
    "freddy_basketball_shot",
    "hooper_detection_v6",
    "aixcross_rim_backboard",
)


@dataclass
class ImageRecord:
    source: str
    source_version: str
    source_split: str
    original_image_id: str
    original_file_name: str
    src_path: Path
    width: int
    height: int
    boxes: List[Tuple[str, List[float], int]]  # (canonical class, [x, y, w, h], iscrowd)
    dropped_raw: List[str]
    group_key: str
    license: str
    url: str
    is_owner: bool = False
    session_id: str = ""
    video_sha256: str = ""
    frame_index: Optional[int] = None
    is_holdout: bool = False
    dhash: Optional[int] = None
    split: str = ""
    out_file_name: str = ""

    def class_counts(self) -> Counter:
        return Counter(c for c, _, _ in self.boxes)


@dataclass
class BuildLog:
    mapping: Counter = field(default_factory=Counter)  # (source, raw_name, canonical_or_DROP)
    dropped: List[Dict[str, str]] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def warn(self, message: str) -> None:
        self.warnings.append(message)
        print(f"WARNING: {message}", file=sys.stderr)

    def drop(self, rec: ImageRecord, reason: str) -> None:
        self.dropped.append(
            {
                "source": rec.source,
                "original_image_id": rec.original_image_id,
                "original_file_name": rec.original_file_name,
                "session_id": rec.session_id,
                "reason": reason,
            }
        )


# --------------------------------------------------------------------------- utilities


def normalize_name(raw: str) -> str:
    name = str(raw).strip().lower().replace("_", " ").replace("-", " ")
    return re.sub(r"\s+", " ", name)


def map_class(raw: str, classes: Sequence[str], hoop_as: str) -> Optional[str]:
    """Canonical class for a raw label, or None when the label is dropped."""
    name = normalize_name(raw)
    if name in HOOP_LIKE_RAW and hoop_as == "drop":
        return None
    canonical = CLASS_ALIASES.get(name)
    if canonical is None or canonical not in classes:
        return None
    return canonical


def unit_hash(text: str, seed: int) -> float:
    digest = hashlib.sha1(f"{seed}:{text}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") / float(1 << 64)


def safe_token(text: str, limit: int = 60) -> str:
    token = re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("._")
    return (token or "img")[:limit]


_RF_SUFFIX = re.compile(r"\.rf\.[0-9a-f]+$", re.IGNORECASE)
_EXT_SUFFIX = re.compile(r"_(jpe?g|png|bmp|webp)$", re.IGNORECASE)
_FRAME_SUFFIX = re.compile(r"(?:[-_ ]?(?:frame|frm|f)?[-_ ]?\d+|\s*\(\d+\))$", re.IGNORECASE)


def public_group_key(file_name: str) -> str:
    """Approximate source-video key from a Roboflow export file name.

    ``IMG_1234_mp4-0005_jpg.rf.<hash>.jpg`` -> ``img_1234_mp4``. Frames of one video
    share a key, so a group split keeps them together.
    """
    stem = Path(file_name).stem
    stem = _RF_SUFFIX.sub("", stem)
    stem = _EXT_SUFFIX.sub("", stem)
    stem = _FRAME_SUFFIX.sub("", stem, count=1)
    stem = stem.strip(" _-.").lower()
    return stem or Path(file_name).stem.lower()


def read_gray_small(path: Path) -> Optional[np.ndarray]:
    if cv2 is None:
        raise RuntimeError("opencv-python is required for hashing; install it or pass --no-dedupe")
    try:
        data = np.fromfile(str(path), dtype=np.uint8)
    except OSError:
        return None
    if data.size == 0:
        return None
    img = cv2.imdecode(data, cv2.IMREAD_REDUCED_GRAYSCALE_2)
    return img


def dhash64(gray: np.ndarray) -> int:
    small = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    bits = (small[:, 1:] > small[:, :-1]).flatten()
    value = 0
    for bit in bits:
        value = (value << 1) | int(bit)
    return value


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


class NearDuplicateIndex:
    """Multi-index hashing: with ``threshold + 1`` bands, two hashes within the
    Hamming threshold share at least one identical band (pigeonhole)."""

    def __init__(self, threshold: int):
        self.threshold = threshold
        self.bands = threshold + 1
        self.band_bits = [64 // self.bands + (1 if i < 64 % self.bands else 0) for i in range(self.bands)]
        self.tables: List[Dict[int, List[Tuple[int, int]]]] = [defaultdict(list) for _ in range(self.bands)]

    def _band_values(self, h: int) -> List[int]:
        values, shift = [], 0
        for bits in self.band_bits:
            values.append((h >> shift) & ((1 << bits) - 1))
            shift += bits
        return values

    def find(self, h: int) -> Optional[int]:
        for table, value in zip(self.tables, self._band_values(h)):
            for other_hash, other_idx in table.get(value, ()):
                if hamming(h, other_hash) <= self.threshold:
                    return other_idx
        return None

    def add(self, h: int, idx: int) -> None:
        for table, value in zip(self.tables, self._band_values(h)):
            table[value].append((h, idx))


def split_counts(records: Iterable[ImageRecord]) -> Dict[str, Dict[str, int]]:
    out: Dict[str, Dict[str, int]] = {}
    for rec in records:
        row = out.setdefault(rec.split or "unsplit", Counter())
        row["images"] += 1
        for cls, n in rec.class_counts().items():
            row[cls] += n
        if not rec.boxes:
            row["images_without_boxes"] += 1
    return {k: dict(v) for k, v in out.items()}


# --------------------------------------------------------------------------- loading


def find_coco_json(split_dir: Path) -> Optional[Path]:
    preferred = split_dir / "_annotations.coco.json"
    if preferred.exists():
        return preferred
    candidates = sorted(split_dir.glob("*.json"))
    return candidates[0] if candidates else None


def load_coco_export(
    root: Path,
    source: str,
    source_version: str,
    license_name: str,
    url: str,
    classes: Sequence[str],
    hoop_as: str,
    log: BuildLog,
) -> List[ImageRecord]:
    """Load a Roboflow-style COCO export (train/valid/test folders)."""
    records: List[ImageRecord] = []
    split_dirs = []
    for name in ("train", "valid", "val", "test"):
        d = root / name
        if d.is_dir():
            split_dirs.append((("valid" if name == "val" else name), d))
    if not split_dirs and find_coco_json(root):
        split_dirs.append(("train", root))
    if not split_dirs:
        log.warn(f"{source}: no train/valid/test folders with COCO JSON under {root}")
        return records

    for split_name, split_dir in split_dirs:
        ann_path = find_coco_json(split_dir)
        if ann_path is None:
            log.warn(f"{source}: no COCO JSON in {split_dir}")
            continue
        with ann_path.open("r", encoding="utf-8") as fh:
            coco = json.load(fh)
        cat_names = {int(c["id"]): str(c["name"]) for c in coco.get("categories", [])}
        anns_by_image: Dict[int, List[dict]] = defaultdict(list)
        for ann in coco.get("annotations", []):
            anns_by_image[int(ann["image_id"])].append(ann)
        for img in coco.get("images", []):
            img_id = int(img["id"])
            file_name = str(img["file_name"])
            src_path = split_dir / file_name
            if not src_path.exists():
                src_path = split_dir / Path(file_name).name
            width, height = int(img.get("width", 0)), int(img.get("height", 0))
            boxes, dropped_raw = convert_annotations(
                anns_by_image.get(img_id, []), cat_names, width, height, classes, hoop_as, source, log
            )
            records.append(
                ImageRecord(
                    source=source,
                    source_version=source_version,
                    source_split=split_name,
                    original_image_id=str(img_id),
                    original_file_name=file_name,
                    src_path=src_path,
                    width=width,
                    height=height,
                    boxes=boxes,
                    dropped_raw=dropped_raw,
                    group_key=f"{source}:{public_group_key(file_name)}",
                    license=license_name,
                    url=url,
                )
            )
    return records


def convert_annotations(
    anns: Sequence[dict],
    cat_names: Dict[int, str],
    width: int,
    height: int,
    classes: Sequence[str],
    hoop_as: str,
    source: str,
    log: BuildLog,
) -> Tuple[List[Tuple[str, List[float], int]], List[str]]:
    boxes: List[Tuple[str, List[float], int]] = []
    dropped_raw: List[str] = []
    for ann in anns:
        raw = cat_names.get(int(ann.get("category_id", -1)), f"id{ann.get('category_id')}")
        canonical = map_class(raw, classes, hoop_as)
        norm = normalize_name(raw)
        if canonical is None:
            reason = "DROP" if (norm in DROP_CLASSES or norm in CLASS_ALIASES) else "DROP_UNKNOWN"
            log.mapping[(source, raw, reason)] += 1
            dropped_raw.append(norm)
            continue
        bbox = ann.get("bbox")
        if not bbox or len(bbox) != 4:
            log.mapping[(source, raw, "DROP_NO_BBOX")] += 1
            continue
        x, y, w, h = (float(v) for v in bbox)
        x0, y0 = max(0.0, x), max(0.0, y)
        x1 = min(float(width), x + w) if width > 0 else x + w
        y1 = min(float(height), y + h) if height > 0 else y + h
        if x1 - x0 < 1.0 or y1 - y0 < 1.0:
            log.mapping[(source, raw, "DROP_DEGENERATE_BOX")] += 1
            continue
        log.mapping[(source, raw, canonical)] += 1
        boxes.append((canonical, [round(x0, 2), round(y0, 2), round(x1 - x0, 2), round(y1 - y0, 2)], int(ann.get("iscrowd", 0))))
    return boxes, sorted(set(dropped_raw))


def load_frames_manifests(paths: Sequence[Path]) -> Dict[str, Dict[str, str]]:
    """file_name -> row, from extract_frames.py manifests."""
    rows: Dict[str, Dict[str, str]] = {}
    for path in paths:
        with path.open("r", encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                name = row.get("file_name")
                if name:
                    rows[Path(name).name] = row
    return rows


def load_owner_labels(
    owner_dir: Path,
    owner_images_dir: Optional[Path],
    owner_manifests: Sequence[Path],
    session_regex: str,
    holdout: set,
    classes: Sequence[str],
    hoop_as: str,
    log: BuildLog,
) -> List[ImageRecord]:
    """Load owner COCO exports (CVAT 'COCO 1.0', Label Studio 'COCO')."""
    manifests = list(owner_manifests) + sorted(owner_dir.rglob("frames_manifest.csv"))
    if owner_images_dir is not None:
        manifests += sorted(owner_images_dir.rglob("frames_manifest.csv"))
    manifest_rows = load_frames_manifests(sorted(set(manifests)))
    pattern = re.compile(session_regex)

    image_index: Dict[str, Path] = {}
    for base in [owner_dir] + ([owner_images_dir] if owner_images_dir else []):
        for p in base.rglob("*"):
            if p.suffix.lower() in PUBLIC_IMAGE_EXTS:
                image_index.setdefault(p.name, p)

    records: List[ImageRecord] = []
    seen_names: set = set()
    for json_path in sorted(owner_dir.rglob("*.json")):
        try:
            with json_path.open("r", encoding="utf-8") as fh:
                coco = json.load(fh)
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(coco, dict) or "images" not in coco or "annotations" not in coco:
            continue
        cat_names = {int(c["id"]): str(c["name"]) for c in coco.get("categories", [])}
        anns_by_image: Dict[int, List[dict]] = defaultdict(list)
        for ann in coco["annotations"]:
            anns_by_image[int(ann["image_id"])].append(ann)
        for img in coco["images"]:
            file_name = str(img["file_name"])
            base = Path(file_name).name
            if base in seen_names:
                log.warn(f"owner: {base} appears in more than one COCO file; keeping the first ({json_path})")
                continue
            candidates = [
                json_path.parent / file_name,
                json_path.parent / "images" / base,
                json_path.parent.parent / "images" / file_name,
                json_path.parent.parent / "images" / base,
            ]
            if owner_images_dir is not None:
                candidates += [owner_images_dir / file_name, owner_images_dir / base]
            src = next((c for c in candidates if c.exists()), image_index.get(base))
            if src is None:
                log.warn(f"owner: image file for {file_name} (from {json_path.name}) not found; skipped")
                continue
            seen_names.add(base)
            row = manifest_rows.get(base, {})
            session = row.get("session_id", "")
            if not session:
                match = pattern.match(base)
                session = match.group("session") if match and "session" in match.groupdict() else ""
            if not session:
                session = json_path.stem
                log.warn(f"owner: no session id for {base}; using COCO file stem '{session}'")
            frame_index = row.get("frame_index")
            if not frame_index:
                fm = re.search(r"__f(\d+)", base)
                frame_index = fm.group(1) if fm else None
            width, height = int(img.get("width", 0)), int(img.get("height", 0))
            boxes, dropped_raw = convert_annotations(
                anns_by_image.get(int(img["id"]), []), cat_names, width, height, classes, hoop_as, "owner", log
            )
            records.append(
                ImageRecord(
                    source="owner",
                    source_version=json_path.name,
                    source_split="",
                    original_image_id=str(img["id"]),
                    original_file_name=file_name,
                    src_path=src,
                    width=width,
                    height=height,
                    boxes=boxes,
                    dropped_raw=dropped_raw,
                    group_key=f"owner:{session}",
                    license="owner-captured (consent recorded per session)",
                    url="",
                    is_owner=True,
                    session_id=session,
                    video_sha256=row.get("video_sha256", ""),
                    frame_index=int(frame_index) if frame_index not in (None, "") else None,
                    is_holdout=session in holdout,
                )
            )
    return records


def download_roboflow(spec_name: str, workspace: str, project: str, version: int, raw_dir: Path, api_key: str) -> Path:
    location = raw_dir / f"{spec_name}__{workspace}__{project}__v{version}"
    if (location / "train").is_dir() and find_coco_json(location / "train"):
        print(f"[download] reuse {location}")
        return location
    try:
        from roboflow import Roboflow
    except ImportError as exc:
        raise SystemExit("The 'roboflow' package is required for downloads: pip install roboflow") from exc
    print(f"[download] {workspace}/{project}/{version} -> {location}")
    rf = Roboflow(api_key=api_key)
    dataset = rf.workspace(workspace).project(project).version(version).download(
        "coco", location=str(location), overwrite=False
    )
    return Path(getattr(dataset, "location", location))


# --------------------------------------------------------------------------- core steps


def parse_kv(items: Sequence[str], what: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for item in items or []:
        if "=" not in item:
            raise SystemExit(f"{what} expects NAME=VALUE, got {item!r}")
        key, value = item.split("=", 1)
        out[key.strip()] = value.strip()
    return out


def parse_csv_list(text: Optional[str]) -> List[str]:
    return [t.strip() for t in (text or "").split(",") if t.strip()]


def cap_records(records: List[ImageRecord], cap: Optional[int], seed: int, log: BuildLog, label: str) -> List[ImageRecord]:
    if cap is None or len(records) <= cap:
        return records
    rng = random.Random(f"{seed}:{label}")
    keep_idx = set(rng.sample(range(len(records)), cap))
    kept = []
    for i, rec in enumerate(records):
        if i in keep_idx:
            kept.append(rec)
        else:
            log.drop(rec, f"capped_by_max_images({cap})")
    return kept


def dedupe(records: List[ImageRecord], threshold: int, log: BuildLog) -> List[ImageRecord]:
    """Keep the first of each near-duplicate set. Callers order records so owner
    holdout frames come first; a public or train copy is dropped instead."""
    index = NearDuplicateIndex(threshold)
    kept: List[ImageRecord] = []
    started = time.time()
    for i, rec in enumerate(records):
        gray = read_gray_small(rec.src_path)
        if gray is None:
            log.drop(rec, "unreadable_image")
            continue
        if rec.width <= 0 or rec.height <= 0:
            full = cv2.imdecode(np.fromfile(str(rec.src_path), dtype=np.uint8), cv2.IMREAD_UNCHANGED)
            rec.height, rec.width = full.shape[:2]
        rec.dhash = dhash64(gray)
        match = index.find(rec.dhash)
        if match is not None:
            other = kept[match]
            log.drop(rec, f"near_duplicate_of:{other.source}:{other.original_file_name}")
            continue
        index.add(rec.dhash, len(kept))
        kept.append(rec)
        if (i + 1) % 5000 == 0:
            print(f"[dedupe] {i + 1}/{len(records)} hashed, {len(kept)} kept ({time.time() - started:.0f}s)")
    return kept


def assign_splits(
    records: List[ImageRecord],
    args: argparse.Namespace,
    owner_valid_sessions: set,
    log: BuildLog,
) -> None:
    group_sizes = Counter(rec.group_key for rec in records if not rec.is_owner)
    source_sizes = Counter(rec.source for rec in records if not rec.is_owner)
    oversized = {
        g for g, n in group_sizes.items() if n > args.max_group_frac * source_sizes[g.split(":", 1)[0]] and n > 50
    }
    for g in sorted(oversized):
        log.warn(
            f"group '{g}' holds {group_sizes[g]} images (> {args.max_group_frac:.0%} of its source); "
            "file names are probably generic, so it is split per image instead of per group"
        )
    for rec in records:
        if rec.is_owner:
            if rec.is_holdout:
                rec.split = "test"
            elif rec.session_id in owner_valid_sessions:
                rec.split = "valid"
            else:
                u = unit_hash(f"owner|{rec.session_id}", args.seed)
                rec.split = "valid" if u < args.owner_valid_frac else "train"
            continue
        if args.keep_source_splits and rec.source_split in SPLITS:
            rec.split = rec.source_split
            continue
        key = rec.group_key
        if key in oversized:
            key = f"{key}|{rec.original_file_name}"
            rec.group_key = key
        u = unit_hash(key, args.seed)
        if u < args.public_test_frac:
            rec.split = "test"
        elif u < args.public_test_frac + args.public_valid_frac:
            rec.split = "valid"
        else:
            rec.split = "train"


def leakage_checks(records: Sequence[dict], holdout: set, keep_source_splits: bool) -> Dict[str, object]:
    """Works on manifest-like dicts so --check-only can reuse it."""
    splits_by_group: Dict[str, set] = defaultdict(set)
    splits_by_session: Dict[str, set] = defaultdict(set)
    splits_by_video: Dict[str, set] = defaultdict(set)
    holdout_violations = []
    for row in records:
        split = row["split"]
        splits_by_group[row["group_key"]].add(split)
        if row.get("session_id"):
            splits_by_session[row["session_id"]].add(split)
            if row["session_id"] in holdout and split != "test":
                holdout_violations.append(row["out_file_name"])
        if row.get("video_sha256"):
            splits_by_video[row["video_sha256"]].add(split)
    multi = lambda d: sorted(k for k, v in d.items() if len(v) > 1)  # noqa: E731
    report = {
        "groups_in_multiple_splits": multi(splits_by_group),
        "owner_sessions_in_multiple_splits": multi(splits_by_session),
        "owner_videos_in_multiple_splits": multi(splits_by_video),
        "holdout_frames_outside_test": holdout_violations,
        "holdout_sessions_present": sorted(s for s in holdout if s in splits_by_session),
        "holdout_sessions_missing": sorted(s for s in holdout if s not in splits_by_session),
        "note": (
            "Group keys for public images are derived from Roboflow file names and only approximate the source "
            "video; public valid/test scores can still be optimistic. Owner holdout sessions are the honest test."
        ),
    }
    hard = report["owner_sessions_in_multiple_splits"] or report["owner_videos_in_multiple_splits"] or holdout_violations
    soft = report["groups_in_multiple_splits"] and not keep_source_splits
    report["ok"] = not hard and not soft
    return report


def write_dataset(records: List[ImageRecord], out_dir: Path, classes: Sequence[str], link: bool) -> None:
    categories = [{"id": i + 1, "name": c, "supercategory": c} for i, c in enumerate(classes)]
    cat_id = {c["name"]: c["id"] for c in categories}
    licenses: Dict[str, int] = {}
    used_names: set = set()
    for split in SPLITS:
        (out_dir / split).mkdir(parents=True, exist_ok=True)
    per_split: Dict[str, dict] = {
        split: {
            "info": {
                "description": "Basketball All Net AI merged detector dataset",
                "version": BUILDER_VERSION,
                "date_created": time.strftime("%Y-%m-%dT%H:%M:%S"),
            },
            "licenses": [],
            "categories": categories,
            "images": [],
            "annotations": [],
        }
        for split in SPLITS
    }
    ann_id = 1
    for img_id, rec in enumerate(records, start=1):
        digest = hashlib.sha1(str(rec.src_path).encode("utf-8")).hexdigest()[:8]
        ext = rec.src_path.suffix.lower() or ".jpg"
        name = f"{safe_token(rec.source, 24)}__{safe_token(Path(rec.original_file_name).stem)}__{digest}{ext}"
        while name in used_names:
            name = f"{Path(name).stem}x{ext}"
        used_names.add(name)
        rec.out_file_name = name
        dst = out_dir / rec.split / name
        if not dst.exists():
            if link:
                try:
                    os.link(rec.src_path, dst)
                except OSError:
                    shutil.copy2(rec.src_path, dst)
            else:
                shutil.copy2(rec.src_path, dst)
        lic_id = licenses.setdefault(rec.license, len(licenses) + 1)
        coco = per_split[rec.split]
        coco["images"].append(
            {
                "id": img_id,
                "file_name": name,
                "width": rec.width,
                "height": rec.height,
                "license": lic_id,
                "extra": {"source": rec.source, "original_image_id": rec.original_image_id, "session_id": rec.session_id},
            }
        )
        for cls, (x, y, w, h), iscrowd in rec.boxes:
            coco["annotations"].append(
                {
                    "id": ann_id,
                    "image_id": img_id,
                    "category_id": cat_id[cls],
                    "bbox": [x, y, w, h],
                    "area": round(w * h, 2),
                    "iscrowd": iscrowd,
                }
            )
            ann_id += 1
    license_list = [{"id": i, "name": n, "url": ""} for n, i in sorted(licenses.items(), key=lambda kv: kv[1])]
    for split, coco in per_split.items():
        coco["licenses"] = license_list
        with (out_dir / split / "_annotations.coco.json").open("w", encoding="utf-8") as fh:
            json.dump(coco, fh)


BOX_COLORS = {"basketball": (0, 140, 255), "rim": (0, 0, 255), "backboard": (255, 120, 0), "net": (200, 0, 200)}


def write_audit_sheets(records: Sequence[ImageRecord], out_dir: Path, n_images: int, seed: int, per_sheet: int = 12) -> int:
    """Contact sheets of random images with boxes drawn, for the manual label audit
    (box tightness, missing balls, rim vs hoop-with-net)."""
    if cv2 is None or n_images <= 0:
        return 0
    rng = random.Random(f"audit:{seed}")
    pool = [r for r in records if r.boxes]
    picked = rng.sample(pool, min(n_images, len(pool)))
    sheet_dir = out_dir / "audit"
    sheet_dir.mkdir(parents=True, exist_ok=True)
    cell_w, cell_h, cols = 480, 300, 4
    sheets = 0
    for start in range(0, len(picked), per_sheet):
        chunk = picked[start:start + per_sheet]
        rows_n = -(-len(chunk) // cols)
        canvas = np.full((rows_n * cell_h, cols * cell_w, 3), 30, dtype=np.uint8)
        for i, rec in enumerate(chunk):
            img = cv2.imdecode(np.fromfile(str(rec.src_path), dtype=np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                continue
            scale = min(cell_w / img.shape[1], cell_h / img.shape[0])
            small = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            for cls, (x, y, w, h), _ in rec.boxes:
                cv2.rectangle(small, (int(x * scale), int(y * scale)), (int((x + w) * scale), int((y + h) * scale)),
                              BOX_COLORS.get(cls, (0, 255, 0)), 1)
            cv2.putText(small, f"{rec.source}:{Path(rec.original_file_name).stem[:28]}", (3, 12),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
            r, c = divmod(i, cols)
            canvas[r * cell_h: r * cell_h + small.shape[0], c * cell_w: c * cell_w + small.shape[1]] = small
        cv2.imencode(".jpg", canvas, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tofile(str(sheet_dir / f"audit_{sheets:02d}.jpg"))
        sheets += 1
    return sheets


MANIFEST_FIELDS = [
    "out_file_name",
    "split",
    "source",
    "source_version",
    "source_split",
    "original_image_id",
    "original_file_name",
    "group_key",
    "session_id",
    "video_sha256",
    "frame_index",
    "is_owner",
    "is_holdout",
    "width",
    "height",
    "n_basketball",
    "n_rim",
    "n_backboard",
    "n_net",
    "dropped_raw_classes",
    "dhash",
    "license",
    "url",
]


def manifest_rows(records: Sequence[ImageRecord]) -> List[dict]:
    rows = []
    for rec in records:
        counts = rec.class_counts()
        rows.append(
            {
                "out_file_name": rec.out_file_name,
                "split": rec.split,
                "source": rec.source,
                "source_version": rec.source_version,
                "source_split": rec.source_split,
                "original_image_id": rec.original_image_id,
                "original_file_name": rec.original_file_name,
                "group_key": rec.group_key,
                "session_id": rec.session_id,
                "video_sha256": rec.video_sha256,
                "frame_index": "" if rec.frame_index is None else rec.frame_index,
                "is_owner": int(rec.is_owner),
                "is_holdout": int(rec.is_holdout),
                "width": rec.width,
                "height": rec.height,
                "n_basketball": counts.get("basketball", 0),
                "n_rim": counts.get("rim", 0),
                "n_backboard": counts.get("backboard", 0),
                "n_net": counts.get("net", 0),
                "dropped_raw_classes": ";".join(rec.dropped_raw),
                "dhash": "" if rec.dhash is None else f"{rec.dhash:016x}",
                "license": rec.license,
                "url": rec.url,
            }
        )
    return rows


def write_csv(path: Path, rows: Sequence[dict], fields: Sequence[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(fields))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fields})


def attribution_text(used: Dict[str, Tuple[SourceSpec, str]]) -> str:
    lines = [
        "Basketball All Net AI - merged detector dataset - attribution",
        "",
        "This dataset combines third-party images released on Roboflow Universe under the licenses",
        "declared by their uploaders. Licenses and image rights are uploader-declared and were not",
        "independently verified. Boxes were remapped to the classes basketball / rim / backboard",
        "(and optionally net); other classes were removed and near-duplicate images were dropped.",
        "These are modifications under CC BY 4.0 section 3(a)(1)(B).",
        "",
    ]
    for spec, ref in used.values():
        lines += [
            f"- \"{spec.project}\" by {spec.author}, {spec.url} (downloaded as {ref}),",
            f"  license {spec.license} (https://creativecommons.org/licenses/by/4.0/). Changes were made.",
        ]
    lines += ["", "Owner-captured frames (if any) are not licensed for redistribution."]
    return "\n".join(lines) + "\n"


def print_mapping_table(classes: Sequence[str], hoop_as: str) -> None:
    print("Class mapping (normalised raw name -> canonical):")
    for raw in sorted(CLASS_ALIASES):
        target = map_class(raw, classes, hoop_as) or "DROP (class not enabled)"
        print(f"  {raw:18s} -> {target}")
    print("  dropped on purpose: " + ", ".join(sorted(DROP_CLASSES)))
    print("  any other raw name -> DROP_UNKNOWN (counted in class_mapping_report.csv)")


def resolve_sources(args: argparse.Namespace) -> List[Tuple[str, Optional[SourceSpec], Optional[str], Optional[Tuple[str, str, int]]]]:
    """[(name, spec, local_path, (ws, project, version))]."""
    overrides = parse_kv(args.override, "--override")
    locals_ = parse_kv(args.local_source, "--local-source")
    names = parse_csv_list(args.sources) if args.sources else list(DEFAULT_SOURCE_ORDER)
    for extra in locals_:
        if extra not in names:
            names.append(extra)
    resolved = []
    for name in names:
        spec = SOURCES.get(name)
        if name in locals_:
            resolved.append((name, spec, locals_[name], None))
            continue
        if spec is None:
            raise SystemExit(f"Unknown source {name!r}. Known: {', '.join(SOURCES)} (or use --local-source)")
        if name in overrides:
            parts = overrides[name].strip("/").split("/")
            if len(parts) != 3 or not parts[2].isdigit():
                raise SystemExit(f"--override {name} must look like workspace/project/version")
            resolved.append((name, spec, None, (parts[0], parts[1], int(parts[2]))))
        elif spec.version is not None:
            resolved.append((name, spec, None, (spec.workspace, spec.project, spec.version)))
        else:
            resolved.append((name, spec, None, None))
    return resolved


def check_only(dataset_dir: Path, holdout: set) -> int:
    manifest = dataset_dir / "manifest.csv"
    if not manifest.exists():
        print(f"No manifest.csv in {dataset_dir}", file=sys.stderr)
        return 2
    with manifest.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    report_path = dataset_dir / "build_report.json"
    keep_source_splits = False
    if report_path.exists():
        with report_path.open("r", encoding="utf-8") as fh:
            build = json.load(fh)
        keep_source_splits = bool(build.get("args", {}).get("keep_source_splits"))
        holdout = holdout or set(build.get("args", {}).get("holdout_sessions_list", []))
    report = leakage_checks(rows, holdout, keep_source_splits)
    for split in SPLITS:
        ann = dataset_dir / split / "_annotations.coco.json"
        on_disk = len(json.loads(ann.read_text(encoding="utf-8"))["images"]) if ann.exists() else 0
        in_manifest = sum(1 for r in rows if r["split"] == split)
        print(f"{split:5s}: {on_disk} images in COCO JSON, {in_manifest} in manifest")
        if on_disk != in_manifest:
            report["ok"] = False
    print(json.dumps({k: (v[:20] if isinstance(v, list) else v) for k, v in report.items()}, indent=2))
    return 0 if report["ok"] else 1


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Download, remap, de-duplicate and group-split basketball detector datasets into one COCO dataset.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--out", type=Path, help="Output dataset directory (train/valid/test + manifest).")
    p.add_argument("--raw-dir", type=Path, help="Where Roboflow downloads are cached (default: <out>_raw).")
    p.add_argument("--sources", help=f"Comma list of sources (default: {','.join(DEFAULT_SOURCE_ORDER)}).")
    p.add_argument("--override", action="append", default=[], metavar="NAME=WS/PROJECT/VERSION",
                   help="Download NAME from another workspace/project/version (e.g. your fork).")
    p.add_argument("--local-source", action="append", default=[], metavar="NAME=PATH",
                   help="Use an already-downloaded Roboflow COCO export (train/valid/test folders).")
    p.add_argument("--api-key-env", default="ROBOFLOW_API_KEY", help="Environment variable holding the API key.")
    p.add_argument("--classes", default=",".join(DEFAULT_CLASSES),
                   help="Canonical classes to keep, any of: " + ",".join(CANONICAL_ORDER))
    p.add_argument("--hoop-as", choices=("rim", "drop"), default="rim",
                   help="Treat raw 'hoop'/'basket' boxes as rim, or drop them.")
    p.add_argument("--drop-images-with-classes", default="",
                   help="Drop whole images that contain any of these raw classes (e.g. 'made').")
    p.add_argument("--keep-empty-public", action="store_true",
                   help="Keep public images with no remaining boxes (dropped by default: unknown label completeness).")
    p.add_argument("--owner-dir", type=Path, help="Folder with owner COCO JSON exports (searched recursively).")
    p.add_argument("--owner-images-dir", type=Path, help="Extra folder to search for owner images.")
    p.add_argument("--owner-manifest", action="append", type=Path, default=[],
                   help="frames_manifest.csv from extract_frames.py (auto-discovered inside --owner-dir).")
    p.add_argument("--owner-session-regex", default=r"^(?P<session>.+?)__[0-9a-f]{12}__f\d+",
                   help="Regex with a 'session' group applied to owner file names when no manifest row exists.")
    p.add_argument("--holdout-sessions", default="",
                   help="Comma list of owner session ids that may only appear in test.")
    p.add_argument("--owner-valid-sessions", default="", help="Comma list of owner sessions forced into valid.")
    p.add_argument("--owner-valid-frac", type=float, default=0.15,
                   help="Fraction of remaining owner sessions (hashed by session) sent to valid.")
    p.add_argument("--public-valid-frac", type=float, default=0.10)
    p.add_argument("--public-test-frac", type=float, default=0.05)
    p.add_argument("--keep-source-splits", action="store_true",
                   help="Keep Roboflow's original splits for public data (usually random per image: leaky).")
    p.add_argument("--max-group-frac", type=float, default=0.20,
                   help="A public group larger than this share of its source is split per image.")
    p.add_argument("--max-images", type=int,
                   help="Smoke-run cap: total images, divided evenly across sources (owner counts as one).")
    p.add_argument("--max-images-per-source", action="append", default=[], metavar="NAME=N")
    p.add_argument("--dedupe-threshold", type=int, default=3, help="Max dHash Hamming distance for a duplicate.")
    p.add_argument("--no-dedupe", action="store_true")
    p.add_argument("--link", action="store_true", help="Hard-link images instead of copying when possible.")
    p.add_argument("--seed", type=int, default=1337)
    p.add_argument("--force", action="store_true", help="Overwrite a non-empty --out directory.")
    p.add_argument("--audit-sheet", type=int, default=0, metavar="N",
                   help="Also write contact sheets of N random labelled images with boxes drawn (<out>/audit/) "
                        "for the manual label audit.")
    p.add_argument("--dry-run", action="store_true", help="Print the plan and mapping; no network, no writes.")
    p.add_argument("--check-only", type=Path, metavar="DATASET_DIR", help="Re-run leakage checks on a built dataset.")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)
    holdout = set(parse_csv_list(args.holdout_sessions))
    if args.check_only:
        return check_only(args.check_only, holdout)

    classes = [c for c in CANONICAL_ORDER if c in set(parse_csv_list(args.classes))]
    unknown = set(parse_csv_list(args.classes)) - set(CANONICAL_ORDER)
    if unknown or not classes:
        raise SystemExit(f"--classes must be a subset of {CANONICAL_ORDER}; got {args.classes!r}")
    log = BuildLog()
    resolved = resolve_sources(args)

    print(f"build_dataset.py v{BUILDER_VERSION}  classes={classes}  seed={args.seed}")
    print("Sources:")
    for name, spec, local, ref in resolved:
        if local:
            status = f"local export {local}"
        elif ref:
            status = f"download {ref[0]}/{ref[1]}/{ref[2]}"
        else:
            status = "SKIP - no generated version; fork it and pass --override (see DATASETS.txt)"
        lic = spec.license if spec else "unknown (custom local source)"
        print(f"  {name:24s} {lic:10s} {status}")
    if args.owner_dir:
        print(f"Owner labels: {args.owner_dir}  holdout sessions: {sorted(holdout) or 'none'}")
    print(
        f"Split policy: public by group hash (valid {args.public_valid_frac:.0%}, test {args.public_test_frac:.0%})"
        f"{' [keeping source splits]' if args.keep_source_splits else ''}; owner by session "
        f"(valid {args.owner_valid_frac:.0%}, holdout sessions -> test only)"
    )
    print_mapping_table(classes, args.hoop_as)
    if args.dry_run:
        print("Dry run: nothing downloaded or written.")
        return 0

    if not args.out:
        raise SystemExit("--out is required (or use --dry-run / --check-only)")
    out_dir: Path = args.out
    if out_dir.exists() and any(out_dir.iterdir()):
        if not args.force:
            raise SystemExit(f"{out_dir} is not empty; pass --force to overwrite")
        for split in SPLITS:
            shutil.rmtree(out_dir / split, ignore_errors=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = args.raw_dir or out_dir.with_name(out_dir.name + "_raw")
    api_key = os.environ.get(args.api_key_env, "")

    per_source: Dict[str, List[ImageRecord]] = {}
    used: Dict[str, Tuple[SourceSpec, str]] = {}
    for name, spec, local, ref in resolved:
        if local:
            root = Path(local)
            version_label = f"local:{root.name}"
        elif ref:
            if not api_key:
                raise SystemExit(f"Set {args.api_key_env} to download {name} (free key: app.roboflow.com settings)")
            root = download_roboflow(name, ref[0], ref[1], ref[2], raw_dir, api_key)
            version_label = f"{ref[0]}/{ref[1]}/{ref[2]}"
        else:
            log.warn(f"{name}: skipped (no downloadable version). {spec.notes if spec else ''}")
            continue
        license_name = spec.license if spec else "unknown"
        url = spec.url if spec else ""
        recs = load_coco_export(root, name, version_label, license_name, url, classes, args.hoop_as, log)
        print(f"[load] {name}: {len(recs)} images from {root}")
        per_source[name] = recs
        if spec:
            used[name] = (spec, version_label)

    if args.owner_dir:
        owner = load_owner_labels(
            args.owner_dir, args.owner_images_dir, args.owner_manifest, args.owner_session_regex,
            holdout, classes, args.hoop_as, log,
        )
        print(f"[load] owner: {len(owner)} images, sessions={sorted({r.session_id for r in owner})}")
        per_source["owner"] = owner
        for missing in sorted(holdout - {r.session_id for r in owner}):
            log.warn(f"holdout session '{missing}' has no labelled frames")
    elif holdout:
        log.warn("--holdout-sessions given without --owner-dir; it has no effect")

    if not any(per_source.values()):
        raise SystemExit("No images loaded from any source.")

    drop_with = {normalize_name(c) for c in parse_csv_list(args.drop_images_with_classes)}
    per_cap = parse_kv(args.max_images_per_source, "--max-images-per-source")
    global_cap = None
    if args.max_images:
        global_cap = max(1, -(-args.max_images // max(1, len(per_source))))
    ordered: List[ImageRecord] = []
    for name in (["owner"] if "owner" in per_source else []) + [n for n in per_source if n != "owner"]:
        recs = per_source[name]
        filtered = []
        for rec in recs:
            if drop_with and drop_with.intersection(rec.dropped_raw):
                log.drop(rec, "contains_class_in_--drop-images-with-classes")
            elif not rec.boxes and not rec.is_owner and not args.keep_empty_public:
                log.drop(rec, "no_boxes_after_remap(public)")
            elif not rec.src_path.exists():
                log.drop(rec, "image_file_missing")
            else:
                filtered.append(rec)
        cap = int(per_cap[name]) if name in per_cap else global_cap
        filtered = cap_records(filtered, cap, args.seed, log, name)
        filtered.sort(key=lambda r: (not r.is_holdout, r.original_file_name))
        ordered.extend(filtered)

    if args.no_dedupe:
        kept = ordered
        for rec in kept:
            if rec.width <= 0 or rec.height <= 0:
                raise SystemExit(f"{rec.src_path}: width/height missing in COCO; run without --no-dedupe")
    else:
        kept = dedupe(ordered, args.dedupe_threshold, log)
    print(f"[dedupe] kept {len(kept)} of {len(ordered)} images")

    assign_splits(kept, args, set(parse_csv_list(args.owner_valid_sessions)), log)
    write_dataset(kept, out_dir, classes, args.link)
    if args.audit_sheet:
        n_sheets = write_audit_sheets(kept, out_dir, args.audit_sheet, args.seed)
        print(f"[audit] wrote {n_sheets} contact sheet(s) to {out_dir / 'audit'} (review them by eye before training)")
    rows = manifest_rows(kept)
    write_csv(out_dir / "manifest.csv", rows, MANIFEST_FIELDS)
    write_csv(out_dir / "dropped_images.csv", log.dropped,
              ["source", "original_image_id", "original_file_name", "session_id", "reason"])
    write_csv(
        out_dir / "class_mapping_report.csv",
        [{"source": s, "raw_class": r, "mapped_to": m, "boxes": n} for (s, r, m), n in sorted(log.mapping.items())],
        ["source", "raw_class", "mapped_to", "boxes"],
    )
    (out_dir / "ATTRIBUTION.txt").write_text(attribution_text(used), encoding="utf-8")

    coverage = {}
    for name, recs in per_source.items():
        present = sorted({c for r in recs for c, _, _ in r.boxes})
        coverage[name] = present
        missing = [c for c in classes if c not in present]
        if missing and recs:
            log.warn(
                f"source '{name}' never labels {missing}; such objects visible in its images are unlabelled and "
                "act as negatives for those classes (partial-label noise)"
            )
    leakage = leakage_checks(rows, holdout, args.keep_source_splits)
    counts = split_counts(kept)
    for split in SPLITS:
        if not counts.get(split, {}).get("images"):
            log.warn(f"split '{split}' is empty")
    report = {
        "builder_version": BUILDER_VERSION,
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "classes": classes,
        "category_ids": {c: i + 1 for i, c in enumerate(classes)},
        "args": {**{k: (str(v) if isinstance(v, Path) else v) for k, v in vars(args).items()},
                 "holdout_sessions_list": sorted(holdout)},
        "sources": {
            n: {"ref": ref, "license": spec.license, "url": spec.url, "declared_images": spec.declared_images}
            for n, (spec, ref) in used.items()
        },
        "counts_by_split": counts,
        "counts_by_source_and_split": {
            f"{s}|{sp}": n for (s, sp), n in sorted(Counter((r.source, r.split) for r in kept).items())
        },
        "classes_labelled_by_source": coverage,
        "dropped_images_by_reason": dict(Counter(d["reason"].split(":")[0] for d in log.dropped)),
        "leakage": leakage,
        "warnings": log.warnings,
    }
    (out_dir / "build_report.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")

    print(json.dumps(counts, indent=2))
    print(f"Leakage checks ok: {leakage['ok']}")
    print(f"Wrote {out_dir}")
    if not leakage["ok"]:
        print("Leakage check FAILED; see build_report.json", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
