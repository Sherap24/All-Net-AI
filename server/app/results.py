"""Turn pipeline artifacts into API shot objects, stats and insights.

Honesty rules carried over from the pipeline: unknown values are ``None`` (never
0), ``uncertain`` stays ``uncertain`` unless the user corrects it, and every
insight is labelled ``evidence_level="beta_estimate"``.
"""

from __future__ import annotations

import json
import math
import statistics
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import pandas as pd

EVIDENCE = "beta_estimate"

CORRECTION_TO_FINAL = {
    "made": "made",
    "missed": "missed",
    "not_a_shot": "not_a_shot",
    "cant_tell": "uncertain",
}

# API form key -> shot_form_metrics.csv column
FORM_FIELDS = {
    "elbow_angle_deg": "release_elbow_angle_deg",
    "knee_flexion_deg": "knee_flexion_min_deg",
    "release_height_ratio": "wrist_height_relative_to_shoulder_torso",
    "release_above_head_ratio": "wrist_height_relative_to_head_torso",
    "torso_lean_deg": "torso_lean_deg",
    "body_drift_x_ratio": "body_drift_x_torso",
    "body_drift_y_ratio": "body_drift_y_torso",
    "follow_through_s": "follow_through_duration_sec",
    "follow_through_status": "follow_through_status",
    "knee_bend_category": "knee_bend_category",
    "shooting_side": "shooting_side",
    "form_confidence": "form_confidence",
    "threshold_basis": "threshold_basis",
    "notes": "notes",
}
FORM_TAG_FIELDS = {"feedback_tags": "feedback_tags", "descriptive_tags": "descriptive_tags"}


def clean(value: Any) -> Any:
    """NaN/inf/blank -> None; numpy scalars -> Python."""
    if value is None:
        return None
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            value = value.item()
        except (ValueError, AttributeError):
            pass
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if isinstance(value, str) and value.strip() == "":
        return None
    return value


def _num(value: Any, ndigits: int = 3) -> Optional[float]:
    value = clean(value)
    if value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(out) or math.isinf(out):
        return None
    return round(out, ndigits)


def _int(value: Any) -> Optional[int]:
    num = _num(value, 6)
    return int(round(num)) if num is not None else None


def _read_csv(path: Path) -> pd.DataFrame:
    if not path.exists() or path.stat().st_size == 0:
        return pd.DataFrame()
    try:
        return pd.read_csv(path)
    except pd.errors.EmptyDataError:
        return pd.DataFrame()


def plain_reason(text: Any, outcome: str) -> Optional[str]:
    """``"uncertain: weak track"`` -> ``"Weak track"``."""
    text = clean(text)
    if text is None:
        return None
    text = str(text).strip()
    for prefix in (outcome, "made", "missed", "uncertain"):
        if text.lower().startswith(prefix + ":"):
            text = text[len(prefix) + 1:].strip()
            break
    return text[:1].upper() + text[1:] if text else None


def _tags(value: Any) -> List[str]:
    value = clean(value)
    if value is None:
        return []
    return [t.strip() for t in str(value).split(",") if t.strip()]


def parse_artifacts(
    artifact_dir: Path,
    fps: Optional[float],
    thumbs: Iterable[int] = (),
    clips: Iterable[int] = (),
) -> Dict[str, Any]:
    """Read shot_attempts/shot_outcomes/shot_form_metrics CSVs and metrics.json."""
    artifact_dir = Path(artifact_dir)
    attempts = _read_csv(artifact_dir / "shot_attempts.csv")
    outcomes = _read_csv(artifact_dir / "shot_outcomes.csv")
    form = _read_csv(artifact_dir / "shot_form_metrics.csv")
    metrics: Dict[str, Any] = {}
    if (artifact_dir / "metrics.json").exists():
        metrics = json.loads((artifact_dir / "metrics.json").read_text(encoding="utf-8"))

    def by_id(df: pd.DataFrame) -> Dict[int, Dict[str, Any]]:
        if df.empty or "shot_id" not in df.columns:
            return {}
        return {int(r["shot_id"]): r for r in df.to_dict("records")}

    out_by_id, form_by_id, att_by_id = by_id(outcomes), by_id(form), by_id(attempts)
    thumbs, clips = set(thumbs), set(clips)
    shot_ids = sorted(set(att_by_id) | set(out_by_id))
    shots: List[Dict[str, Any]] = []
    for sid in shot_ids:
        att, oc, fm = att_by_id.get(sid, {}), out_by_id.get(sid, {}), form_by_id.get(sid)
        release_frame = _int(oc.get("release_frame", att.get("peak_frame")))
        if release_frame is None:
            release_frame = _int(att.get("peak_frame"))
        outcome = clean(oc.get("outcome")) or "uncertain"
        if outcome not in ("made", "missed", "uncertain"):
            outcome = "uncertain"
        release_time = (
            round(release_frame / fps, 3) if release_frame is not None and fps else None
        )
        form_obj = None
        if fm is not None:
            form_obj = {}
            for key, col in FORM_FIELDS.items():
                val = clean(fm.get(col))
                form_obj[key] = _num(val, 2) if isinstance(val, (int, float)) else val
            for key, col in FORM_TAG_FIELDS.items():
                form_obj[key] = _tags(fm.get(col))
        shots.append(
            {
                "shot_id": sid,
                "release_frame": release_frame,
                "release_time_s": release_time,
                "outcome": outcome,
                "outcome_confidence": _num(oc.get("outcome_confidence"), 3),
                "reason": plain_reason(oc.get("make_miss_reason"), outcome),
                "form": form_obj,
                "thumb": f"thumbs/shot_{sid:03d}.jpg" if sid in thumbs else None,
                "clip": f"clips/shot_{sid:03d}.mp4" if sid in clips else None,
            }
        )

    summary = {
        "hoop_calibration_status": metrics.get("hoop_calibration_status"),
        "hoop_note": metrics.get("hoop_confirmation_note") or metrics.get("auto_rim_detection_note"),
        "hoop_lock_applied": bool(metrics.get("hoop_calibration_lock")),
        "pose_detection_rate": _num(metrics.get("pose_detection_rate"), 3),
        "tracking_quality": clean(metrics.get("tracking_quality")),
        "ball_detection_method": clean(metrics.get("ball_detection_method")),
        "hoop_detection_method": clean(metrics.get("hoop_detection_method")),
        "frames_processed": _int(metrics.get("frames_processed")),
        "outcome_note": clean(metrics.get("make_miss_detection_note")),
    }
    return {"shots": shots, "summary": summary}


# ---------------------------------------------------------------------------
# Stats and insights (computed on read so corrections apply immediately)
# ---------------------------------------------------------------------------


def final_outcome(shot: Dict[str, Any], correction: Optional[str]) -> str:
    if correction:
        return CORRECTION_TO_FINAL.get(correction, "uncertain")
    return shot.get("outcome") or "uncertain"


def compute_stats(
    shots: List[Dict[str, Any]],
    corrections: Dict[int, str],
    reported: List[str],
) -> Dict[str, Any]:
    """``reported`` = labels (made|missed) of shots the user said the app missed."""
    made = missed = uncertain = attempts = corrected = to_review = 0
    for shot in shots:
        corr = corrections.get(int(shot["shot_id"]))
        if corr:
            corrected += 1
        final = final_outcome(shot, corr)
        if final == "not_a_shot":
            continue
        attempts += 1
        if final == "made":
            made += 1
        elif final == "missed":
            missed += 1
        else:
            uncertain += 1
            if not corr:
                # Uncertain and the player has not answered yet (a "can't tell" counts as answered).
                to_review += 1
    for label in reported:
        attempts += 1
        corrected += 1
        if label == "made":
            made += 1
        elif label == "missed":
            missed += 1
        else:
            uncertain += 1
    judged = made + missed
    return {
        "attempts": attempts,
        "made": made,
        "missed": missed,
        "uncertain": uncertain,
        "make_pct": round(100.0 * made / judged, 1) if judged else None,
        "judged": judged,
        "corrected": corrected,
        "to_review": to_review,
    }


def longest_make_streak(finals: List[str]) -> int:
    """Consecutive estimated makes. Uncertain breaks a run (we cannot know it was a make)."""
    best = cur = 0
    for f in finals:
        if f == "not_a_shot":
            continue
        cur = cur + 1 if f == "made" else 0
        best = max(best, cur)
    return best


def _insight(iid: str, text: str, metric: str, value: Any, tier: str = "basic") -> Dict[str, Any]:
    return {
        "id": iid,
        "text": text,
        "metric": metric,
        "value": value,
        "evidence_level": EVIDENCE,
        "tier": tier,
    }


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def compute_insights(
    shots: List[Dict[str, Any]],
    corrections: Dict[int, str],
    stats: Dict[str, Any],
    *,
    hoop_confirmed: bool,
    results: Dict[str, Any],
    include_advanced: bool,
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    finals = [final_outcome(s, corrections.get(int(s["shot_id"]))) for s in shots]

    if results.get("truncated"):
        secs = results.get("analyzed_s")
        out.append(
            _insight(
                "partial_analysis",
                f"Only the first {secs:.0f} s of this video were analyzed (beta limit)."
                if secs else "Only part of this video was analyzed (beta limit).",
                "analyzed_s",
                secs,
            )
        )

    if stats["attempts"] == 0:
        out.append(
            _insight(
                "no_shots",
                "No shot attempts were detected. A fixed camera that sees the shooter's "
                "whole body and the hoop works best.",
                "attempts",
                0,
            )
        )
        return out

    out.append(
        _insight(
            "attempts",
            f"{_plural(stats['attempts'], 'shot attempt')} detected (beta estimate).",
            "attempts",
            stats["attempts"],
        )
    )
    if stats["judged"] > 0:
        out.append(
            _insight(
                "make_rate",
                f"Estimated {stats['made']} made of {stats['judged']} judged "
                f"{'shot' if stats['judged'] == 1 else 'shots'} ({stats['make_pct']:.0f}%).",
                "make_pct",
                stats["make_pct"],
            )
        )

    if stats["uncertain"] > 0:
        n = stats["uncertain"]
        if not hoop_confirmed:
            text = (
                f"{_plural(n, 'shot')} {'is' if n == 1 else 'are'} uncertain because the hoop "
                "was not confirmed. Makes and misses are only judged with a confirmed hoop."
            )
        else:
            reasons = Counter(
                (s.get("reason") or "no reason recorded").split(" (")[0].rstrip(".")
                for s, f in zip(shots, finals)
                if f == "uncertain" and not corrections.get(int(s["shot_id"]))
            )
            top = reasons.most_common(1)
            text = f"{_plural(n, 'shot')} could not be judged"
            text += f"; most common reason: {top[0][0].lower()}." if top else "."
            hoop_note = (results.get("summary") or {}).get("hoop_note")
            if hoop_note and not (results.get("summary") or {}).get("hoop_lock_applied"):
                text += f" Hoop note: {hoop_note}."
        out.append(_insight("uncertain", text, "uncertain", n))

    streak = longest_make_streak(finals)
    if streak >= 2:
        out.append(
            _insight(
                "make_streak",
                f"Longest run of estimated makes in a row: {streak}.",
                "longest_make_streak",
                streak,
            )
        )

    if include_advanced:
        out.extend(_advanced_insights(shots, finals))
    return out


def _spread_insight(shots, finals, key: str, iid: str, label: str) -> Optional[Dict[str, Any]]:
    vals = [
        s["form"][key]
        for s, f in zip(shots, finals)
        if f != "not_a_shot" and s.get("form") and isinstance(s["form"].get(key), (int, float))
    ]
    if len(vals) < 3:
        return None
    mean = statistics.fmean(vals)
    sd = statistics.stdev(vals)
    return _insight(
        iid,
        f"{label} averaged {mean:.0f}° with a spread of ±{sd:.0f}° over {len(vals)} shots "
        "(2D video proxy; lower spread = more repeatable).",
        f"{key}_sd",
        round(sd, 1),
        tier="advanced",
    )


def _advanced_insights(shots, finals) -> List[Dict[str, Any]]:
    out = []
    for key, iid, label in (
        ("elbow_angle_deg", "elbow_consistency", "Release elbow angle"),
        ("knee_flexion_deg", "knee_consistency", "Knee bend"),
    ):
        ins = _spread_insight(shots, finals, key, iid, label)
        if ins:
            out.append(ins)
    return out
