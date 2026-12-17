"""Inspect and edit labels/splits.json (session-level train/val/test splits).

    .\\.venv\\Scripts\\python.exe scripts\\splits.py list
    .\\.venv\\Scripts\\python.exe scripts\\splits.py assign court1_2026-12-20 test
    .\\.venv\\Scripts\\python.exe scripts\\splits.py freeze

Freezing locks the test list (no session may enter or leave it). Freeze before
tuning any threshold.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.eval.labels import (  # noqa: E402
    SPLIT_NAMES,
    LabelValidationError,
    assign_split,
    freeze_splits,
    list_labeled_sessions,
    load_splits,
    save_splits,
    split_of,
)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Manage labels/splits.json")
    ap.add_argument("--labels", type=Path, default=ROOT / "labels")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    a = sub.add_parser("assign")
    a.add_argument("session_id")
    a.add_argument("split", choices=SPLIT_NAMES)
    sub.add_parser("freeze")
    args = ap.parse_args(argv)

    try:
        splits = load_splits(args.labels)
        if args.cmd == "list":
            print(json.dumps(splits, indent=2))
            unassigned = [s for s in list_labeled_sessions(args.labels) if split_of(splits, s) is None]
            print("labeled but unassigned:", ", ".join(unassigned) or "none")
            return 0
        if args.cmd == "assign":
            splits = assign_split(splits, args.session_id, args.split)
        elif args.cmd == "freeze":
            splits = freeze_splits(splits)
        path = save_splits(args.labels, splits)
    except (ValueError, LabelValidationError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
