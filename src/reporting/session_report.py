"""Generate human-readable session summary report."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from src.analysis.shot_detector import GroupedShotAttempt, ShotCandidate


def _fmt(value: Any, suffix: str = "", ndigits: Optional[int] = None) -> str:
    """Format a value for the text report; missing values read ``n/a``, never 0."""
    if value is None:
        return "n/a"
    try:
        if pd.isna(value):
            return "n/a"
    except (TypeError, ValueError):
        pass
    if ndigits is not None and isinstance(value, (int, float)):
        value = round(float(value), ndigits)
    return f"{value}{suffix}"


def build_summary_text(
    metrics: Dict[str, Any],
    shot_candidates: List[ShotCandidate],
    grouped_attempts: List[GroupedShotAttempt],
    session_dir: str,
    form_metrics: Optional[pd.DataFrame] = None,
    form_summary: Optional[Dict[str, Any]] = None,
    shot_outcomes: Optional[pd.DataFrame] = None,
) -> str:
    lines = [
        "Basketball All Net AI — Session Summary",
        "=" * 48,
        f"Session folder: {session_dir}",
        "",
        "Session metrics:",
        f"  Duration (sec):              {_fmt(metrics.get('duration_sec'))}",
        f"  Frames processed:            {metrics.get('frames_processed')}",
        f"  Pose detection rate:         {_fmt(metrics.get('pose_detection_rate'))}",
        f"  Estimated path length:       {metrics.get('estimated_path_length_px')} px",
        f"  Direction changes:           {metrics.get('direction_changes')}",
        f"  Estimated shot attempts:     {metrics.get('estimated_shot_attempts')}",
        f"  Raw shot-motion candidates:  {metrics.get('raw_shot_candidates')}",
        f"  Shot cooldown (sec):         {metrics.get('shot_cooldown_sec')}",
        f"  Avg elbow angle (deg):       {metrics.get('average_elbow_angle_deg')}",
        f"  Avg knee flexion (deg):      {_fmt(metrics.get('average_knee_flexion_deg'))}",
        f"  Avg thigh inclination (deg): {_fmt(metrics.get('average_knee_angle_deg'))}"
        " (legacy 'knee angle', vs vertical)",
        f"  Tracking quality:            {_fmt(metrics.get('tracking_quality'))}",
        "",
        "Shot detection (heuristic, not ground truth):",
        f"  {metrics.get('shot_detection_note') or ''}",
        "  Primary count: estimated shot attempts (grouped shot events).",
        "  Supporting evidence: raw shot-motion candidate frames (rule triggers).",
        "  Candidate frames fire when wrist-above-shoulder, upward motion,",
        "  and/or arm-extension heuristics match on a single frame.",
        "  Without a confirmed rim and a tracked ball, attempts merge nearby candidates using a",
        f"  cooldown window of {metrics.get('shot_cooldown_sec')} sec.",
        "  These are not confirmed makes, misses, or verified shots.",
        "",
        "  Rules: wrist above shoulder, upward wrist motion,",
        "         elbow extension proxy, landmark visibility weighting.",
        "",
    ]

    if grouped_attempts:
        lines.append(
            f"  {len(grouped_attempts)} grouped estimated shot attempt(s):"
        )
        for g in grouped_attempts[:20]:
            lines.append(
                f"    - Shot #{g.shot_id}: frames {g.start_frame}–{g.end_frame} "
                f"(peak {g.peak_frame}, {g.shooting_side}): "
                f"max_conf={_fmt(g.max_confidence, ndigits=2)}, "
                f"{g.candidate_count} raw candidate frame(s)"
            )
        if len(grouped_attempts) > 20:
            lines.append(f"    ... and {len(grouped_attempts) - 20} more")
    else:
        lines.append("  No grouped estimated shot attempts after segmentation.")

    lines.append("")
    if shot_candidates:
        lines.append(
            f"  Raw candidate frames ({len(shot_candidates)} total, first 10):"
        )
        for c in shot_candidates[:10]:
            lines.append(
                f"    - frame {c.frame_index} ({c.side}): "
                f"confidence={c.confidence:.2f} — {c.notes}"
            )
        if len(shot_candidates) > 10:
            lines.append(f"    ... and {len(shot_candidates) - 10} more")
    else:
        lines.append("  No shot-motion candidate frames met the heuristic thresholds.")

    if form_metrics is not None and not form_metrics.empty:
        lines.extend(["", "Per-shot form metrics (pose-based heuristic proxies):"])
        if form_summary:
            lines.append(
                f"  Shots analyzed:              {form_summary.get('shots_analyzed')}"
            )
            lines.append(
                f"  Avg form confidence:         {form_summary.get('avg_form_confidence')}"
            )
            lines.append(
                "  Descriptive counts (not coaching; no evidence these separate better "
                "from worse shots):"
            )
            lines.append(
                f"    Wrist-high-at-release shots:  {form_summary.get('high_release_count')}"
            )
            lines.append(
                f"    Straight-thigh knee shots:    {form_summary.get('limited_knee_loading_count')}"
            )
            lines.append(
                f"  Avg follow-through (sec):    {_fmt(form_summary.get('avg_follow_through_sec'))}"
                " (shots with unknown follow-through are excluded)"
            )
        lines.append("  Not make/miss detection — form proxies only.")
        lines.append(
            "  Release timing is a pose proxy (release_method=pose_proxy), not ball release."
        )
        for _, row in form_metrics.head(20).iterrows():
            tags = row.get("feedback_tags")
            tags = tags if isinstance(tags, str) and tags else "none"
            lines.append(
                f"    - Shot #{int(row['shot_id'])} @ {_fmt(row.get('release_time_sec'), 's')} "
                f"({row.get('shooting_side')}): "
                f"elbow={_fmt(row.get('release_elbow_angle_deg'), ndigits=1)}, "
                f"knee_flexion_min={_fmt(row.get('knee_flexion_min_deg'), ndigits=1)}, "
                f"follow-through={_fmt(row.get('follow_through_duration_sec'), 's')}, "
                f"tags={tags}"
            )
        if len(form_metrics) > 20:
            lines.append(f"    ... and {len(form_metrics) - 20} more")

    lines.extend(["", "Ball/Hoop Outcome Detection:"])
    lines.append(
        f"  Ball detection method:       {metrics.get('ball_detection_method', 'none')}"
    )
    lines.append(
        f"  Hoop detection method:       {metrics.get('hoop_detection_method', 'none')}"
    )
    if metrics.get("hoop_calibration_status"):
        lines.append(
            f"  Hoop calibration status:     {metrics.get('hoop_calibration_status')}"
        )
    if metrics.get("hoop_confirmation_note"):
        lines.append(
            f"  Hoop confirmation:           {metrics.get('hoop_confirmation_note')}"
        )
    if metrics.get("auto_hoop_selection_reason"):
        lines.append(
            f"  Automatic hoop selection:    {metrics.get('auto_hoop_selection_reason')}"
        )
    manual_hoop = metrics.get("manual_hoop_box")
    if manual_hoop:
        lines.append(
            f"  Manual hoop box (pixels):    "
            f"x1={manual_hoop.get('x1')}, y1={manual_hoop.get('y1')}, "
            f"x2={manual_hoop.get('x2')}, y2={manual_hoop.get('y2')}"
        )
    manual_rim = metrics.get("manual_rim_zone")
    if manual_rim:
        lines.append(
            f"  Manual rim zone (pixels):    "
            f"x1={manual_rim.get('x1')}, y1={manual_rim.get('y1')}, "
            f"x2={manual_rim.get('x2')}, y2={manual_rim.get('y2')}"
        )
    if metrics.get("ball_detection_method") == "orange_hsv_fallback":
        lines.append(
            "  Note: orange HSV fallback used for ball (prototype; may fail in bad lighting)."
        )
    if metrics.get("hoop_detection_method") == "auto_rim_fallback":
        lines.append(
            "  Note: automatic rim fallback used for hoop (heuristic; inspect alignment)."
        )
    if metrics.get("auto_rim_detection_note"):
        lines.append(f"  {metrics.get('auto_rim_detection_note')}")
    lines.append(
        f"  Valid ball track points:     {metrics.get('valid_ball_track_points', 0)}"
    )
    lines.append(
        f"  Rejected ball jumps:         {metrics.get('rejected_ball_jumps', 0)}"
    )
    lines.append(
        f"  Interpolated track points:   {metrics.get('interpolated_ball_track_points', 0)}"
    )
    lines.append(
        f"  Estimated makes:             {metrics.get('estimated_makes', 0)}"
    )
    lines.append(
        f"  Estimated misses:            {metrics.get('estimated_misses', 0)}"
    )
    lines.append(
        f"  Uncertain outcomes:          {metrics.get('uncertain_outcomes', 0)}"
    )
    lines.append(
        f"  Known outcomes:              {metrics.get('known_outcomes', 0)}"
    )
    fg = metrics.get("estimated_fg_percent")
    lines.append(
        f"  Estimated FG%:               {fg if fg is not None else 'N/A'}"
    )
    lines.append(f"  {metrics.get('make_miss_detection_note', '')}")
    lines.extend(
        [
            "  Known outcomes are automatic heuristic estimates, not verified ground truth.",
            "  Makes/misses require release-linked ball trajectory evidence.",
            "  Uncertain is preferred when ball tracking is weak.",
        ]
    )
    lines.append(
        "  Limitations: automatic estimates only — not verified ground truth."
    )
    if metrics.get("outcome_limitations"):
        lines.append(f"  {metrics.get('outcome_limitations')}")
    if shot_outcomes is not None and not shot_outcomes.empty:
        lines.append("  Per-shot automatic outcome estimates:")
        for _, row in shot_outcomes.head(20).iterrows():
            lines.append(
                f"    - Shot #{int(row['shot_id'])}: {row.get('outcome')} "
                f"(conf={row.get('outcome_confidence')}, "
                f"frame={row.get('outcome_frame')}) — {row.get('make_miss_reason')}"
            )
        if len(shot_outcomes) > 20:
            lines.append(f"    ... and {len(shot_outcomes) - 20} more")
    else:
        lines.append("  No shot outcome estimates computed.")

    lines.extend(
        [
            "",
            "  Validation checklist:",
            "    [ ] Check detected or manual hoop box alignment on debug frames / annotated video.",
            "    [ ] Check rim/scoring zone (inner dashed box) aligns with rim opening.",
            "    [ ] Check ball boxes during each shot window.",
            "    [ ] Check per-shot debug_shots/*.jpg — track should link release to hoop.",
            "    [ ] Check whether ball track follows the real ball (ball_tracks.csv).",
            "    [ ] Check outcome_frame against annotated video.",
            "    [ ] Treat uncertain as acceptable when evidence is weak.",
        ]
    )

    lines.extend(
        [
            "",
            "Transferability note:",
            "  This pipeline tracks body center, joint angles, path length,",
            "  and direction changes — patterns useful for construction",
            "  activity recognition, ergonomic risk, and unsafe-zone monitoring.",
            "",
            "Limitations:",
            "  - Single-person pose only; occlusions reduce quality.",
            "  - Shot detection is a transparent heuristic, not ground truth.",
            "  - Grouping reduces overcounting but does not verify ball outcome.",
            "  - Make/miss labels require ball+hoop detection and remain estimates.",
            "  - Form metrics are research-grade pose proxies, not coaching verdicts.",
            "  - Knee flexion needs a visible ankle; the legacy 'knee angle' is thigh",
            "    inclination against vertical, not knee flexion.",
            "  - Pixel-based thresholds scale with torso length when it is available.",
            "  - Camera angle and distance strongly affect measurements.",
        ]
    )
    return "\n".join(lines)


def write_summary_report(
    output_path: Path,
    metrics: Dict[str, Any],
    shot_candidates: List[ShotCandidate],
    grouped_attempts: List[GroupedShotAttempt],
    session_dir: str,
    form_metrics: Optional[pd.DataFrame] = None,
    form_summary: Optional[Dict[str, Any]] = None,
    shot_outcomes: Optional[pd.DataFrame] = None,
) -> Path:
    text = build_summary_text(
        metrics,
        shot_candidates,
        grouped_attempts,
        session_dir,
        form_metrics=form_metrics,
        form_summary=form_summary,
        shot_outcomes=shot_outcomes,
    )
    output_path = Path(output_path)
    output_path.write_text(text, encoding="utf-8")
    return output_path
