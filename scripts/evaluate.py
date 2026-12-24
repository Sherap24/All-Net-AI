"""Evaluate saved pipeline sessions against manual labels for one split.

    .\\.venv\\Scripts\\python.exe scripts\\evaluate.py --labels labels --split test
    .\\.venv\\Scripts\\python.exe scripts\\evaluate.py --labels labels --split val \\
        --sessions court1_2026-12-20=sessions/session_20261220_101500
    .\\.venv\\Scripts\\python.exe scripts\\evaluate.py --labels labels --split test --sessions map.json

The labeled-session -> pipeline-folder mapping must be explicit: either
``--sessions <session_id>=<dir>`` (repeatable), a JSON file ``{"<session_id>": "<dir>"}``,
or ``pipeline_session_dir`` in ``labels/<session_id>/meta.json``. Writes the JSON
report (default ``validation/generated/eval_<timestamp>.json``) plus a per-attempt
CSV next to it, and prints a Markdown summary.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.eval.labels import SPLIT_NAMES, LabelValidationError  # noqa: E402
from src.eval.match import DEFAULT_RELEASE_TOL_S, DEFAULT_RIM_TOL_S  # noqa: E402
from src.eval.metrics import DEFAULT_BOOTSTRAP_ITERATIONS, DEFAULT_BOOTSTRAP_SEED  # noqa: E402
from src.eval.report import (  # noqa: E402
    ALL_SPLIT,
    EvaluationSetupError,
    evaluate,
    render_markdown,
    to_jsonable,
)


def parse_session_map(values: List[str]) -> Dict[str, str]:
    """Turn ``sid=dir`` pairs and/or JSON map files into one mapping."""
    out: Dict[str, str] = {}

    def add(sid: str, path: str) -> None:
        sid, path = sid.strip(), path.strip()
        if not sid or not path:
            raise ValueError("bad --sessions value, expected nonempty <session_id>=<dir>")
        if sid in out and out[sid] != path:
            raise ValueError(f"conflicting --sessions folders for {sid!r}")
        out[sid] = path

    class ObjectPairs(list):
        """Preserve duplicate JSON keys and distinguish objects from arrays."""

    for v in values or []:
        if "=" in v:
            sid, path = v.split("=", 1)
            add(sid, path)
            continue
        p = Path(v)
        if not p.is_file():
            raise ValueError(f"--sessions {v!r} is neither <session_id>=<dir> nor an existing JSON file")
        with open(p, encoding="utf-8") as f:
            data = json.load(f, object_pairs_hook=ObjectPairs)
        if not isinstance(data, ObjectPairs) or not all(isinstance(x, str) for _, x in data):
            raise ValueError(f"{p}: expected a JSON object of session_id -> folder")
        for sid, path in data:
            add(sid, path)
    return out


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Evaluate pipeline sessions against manual labels.")
    ap.add_argument("--labels", type=Path, default=ROOT / "labels", help="labels root folder")
    ap.add_argument("--split", default="test", choices=list(SPLIT_NAMES) + [ALL_SPLIT])
    ap.add_argument("--sessions", nargs="*", default=[], help="<session_id>=<pipeline dir> pairs or a JSON map file")
    ap.add_argument("--out", type=Path, default=None, help="report JSON path")
    ap.add_argument("--rim-tol", type=float, default=DEFAULT_RIM_TOL_S, help="rim-crossing match tolerance (s)")
    ap.add_argument("--release-tol", type=float, default=DEFAULT_RELEASE_TOL_S, help="release match tolerance (s)")
    ap.add_argument("--bootstrap", type=int, default=DEFAULT_BOOTSTRAP_ITERATIONS, help="bootstrap iterations")
    ap.add_argument("--seed", type=int, default=DEFAULT_BOOTSTRAP_SEED, help="bootstrap seed")
    return ap


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        mapping = parse_session_map(args.sessions)
        report, joined = evaluate(
            args.labels,
            args.split,
            pipeline_dirs=mapping,
            rim_tol_s=args.rim_tol,
            release_tol_s=args.release_tol,
            bootstrap_iterations=args.bootstrap,
            bootstrap_seed=args.seed,
        )
    except (EvaluationSetupError, LabelValidationError, ValueError, FileNotFoundError) as exc:
        print(f"evaluation not run: {exc}", file=sys.stderr)
        return 2

    out = args.out or (
        ROOT / "validation" / "generated" / f"eval_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(to_jsonable(report), f, indent=2)
    rows_path = out.with_name(out.stem + "_rows.csv")
    joined.to_csv(rows_path, index=False)
    print(render_markdown(report))
    print(f"report: {out}\nper-attempt rows: {rows_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
