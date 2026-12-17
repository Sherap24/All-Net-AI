"""Export app users' shot corrections to ``labels/<session_id>/attempts.csv``.

    python -m server.export_labels --out labels/

Only users with ``consent_training=true`` are exported. Columns follow
``src.eval.labels.LABEL_COLUMNS`` (the existing hand-label schema) plus the same
``meta.json`` next to each file. Rows keep ``label_source`` =
``app_user_correction`` / ``app_user_missed``: they are user feedback, not
``manual_label`` ground truth, so ``src.eval`` will not silently treat them as
an evaluation set (``load_attempt_labels`` rejects non-``manual_label`` sources
by design). Promote rows to ``manual_label`` only after a reviewer checks them.

The labeler is a pseudonymous ``app_user:<user id>``; no email or name is written.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd
from sqlalchemy import select

from server.app.config import Settings
from server.app.db import init_db, iso, make_engine, make_session_factory
from server.app.models import (
    LABEL_KIND_CORRECTION,
    LABEL_KIND_MISSED_SHOT,
    AnalysisSession,
    Label,
    User,
)
from src.eval.labels import ATTEMPTS_FILENAME, LABEL_COLUMNS, META_FILENAME, new_session_meta

OUTCOME_MAP = {"made": "make", "missed": "miss", "cant_tell": "not_determinable"}
CAMERA_MAP = {
    "side": "side",
    "behind": "behind_shooter",
    "baseline": "baseline",
    "front": "front",
    "other": "other",
}


def _blank(v):
    return "" if v is None or (isinstance(v, float) and math.isnan(v)) else v


def rows_for_session(sess: AnalysisSession, labels: List[Label]) -> List[Dict[str, object]]:
    shots = {int(s["shot_id"]): s for s in ((sess.results or {}).get("shots") or [])}
    fps = sess.fps or (sess.results or {}).get("fps")
    orientation = sess.orientation if sess.orientation in ("landscape", "portrait") else None
    video_file = sess.original_filename or ""
    rows = []
    ordered = sorted(
        labels,
        key=lambda lab: (
            0 if lab.kind == LABEL_KIND_CORRECTION else 1,
            lab.shot_id if lab.shot_id is not None else 0,
            lab.time_s or 0.0,
            lab.id,
        ),
    )
    for lab in ordered:
        release_frame: Optional[int] = None
        release_time: Optional[float] = None
        if lab.kind == LABEL_KIND_CORRECTION:
            shot = shots.get(int(lab.shot_id)) if lab.shot_id is not None else None
            if shot is None:
                continue
            release_frame = shot.get("release_frame")
            release_time = shot.get("release_time_s")
            is_attempt = 0 if lab.label == "not_a_shot" else 1
            outcome = OUTCOME_MAP.get(lab.label, "") if is_attempt else ""
            notes = f"app shot_id={lab.shot_id}; model outcome={shot.get('outcome')}"
        elif lab.kind == LABEL_KIND_MISSED_SHOT:
            release_time = lab.time_s
            if lab.time_s is not None and fps:
                release_frame = int(round(lab.time_s * fps))
            is_attempt = 1
            outcome = OUTCOME_MAP.get(lab.label, "not_determinable")
            notes = "shot not detected by the app; time is approximate"
        else:
            continue
        if lab.note:
            notes += f"; user note: {lab.note}"
        rows.append(
            {
                "attempt_id": len(rows) + 1,
                "video_file": video_file,
                "video_sha256": sess.video_sha256 or "",
                "release_frame": _blank(release_frame),
                "rim_cross_frame": "",
                "release_time_s": _blank(release_time),
                "rim_cross_time_s": "",
                "is_attempt": is_attempt,
                "outcome_label": outcome,
                "shot_type": "",
                "net_present": "",
                "camera_position": CAMERA_MAP.get(sess.camera_position or "", ""),
                "orientation": orientation or "",
                "fps": _blank(fps),
                "labeler": f"app_user:{lab.user_id}",
                "label_source": lab.label_source,
                "notes": notes,
            }
        )
    return rows


def export_labels(session_factory, out_dir: Path) -> Dict[str, int]:
    out_dir = Path(out_dir)
    written = {}
    with session_factory() as db:
        sessions = db.scalars(
            select(AnalysisSession)
            .join(User, User.id == AnalysisSession.user_id)
            .where(User.consent_training.is_(True))
            .where(AnalysisSession.labels.any())
            .order_by(AnalysisSession.created_at)
        ).all()
        for sess in sessions:
            labels = [lab for lab in sess.labels if lab.kind in (LABEL_KIND_CORRECTION, LABEL_KIND_MISSED_SHOT)]
            rows = rows_for_session(sess, labels)
            if not rows:
                continue
            folder = out_dir / sess.id
            folder.mkdir(parents=True, exist_ok=True)
            pd.DataFrame(rows, columns=LABEL_COLUMNS).to_csv(folder / ATTEMPTS_FILENAME, index=False)
            meta = new_session_meta(
                sess.id,
                sess.original_filename or "",
                sess.video_sha256,
                sess.fps,
                sess.frame_count,
                sess.frame_w,
                sess.frame_h,
            )
            meta["source"] = "all_net_ai_app"
            meta["app_session_created_at"] = iso(sess.created_at)
            meta["hoop_confirmed"] = bool(sess.hoop_confirmed)
            meta["raw_video_key"] = sess.raw_key if sess.raw_retained else None
            (folder / META_FILENAME).write_text(json.dumps(meta, indent=2), encoding="utf-8")
            written[sess.id] = len(rows)
    return written


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=Path("labels"), help="labels root folder")
    args = ap.parse_args(argv)
    engine = make_engine(Settings.from_env().database_url)
    init_db(engine)
    written = export_labels(make_session_factory(engine), args.out)
    print(json.dumps({"sessions": len(written), "rows": sum(written.values()), "out": str(args.out)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
