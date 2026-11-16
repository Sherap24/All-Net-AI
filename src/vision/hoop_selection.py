"""Select a session-level hoop box from noisy automatic hoop detections."""

from __future__ import annotations

from typing import Dict, List, Optional

import numpy as np
import pandas as pd


def release_points_from_pose(pose_df: pd.DataFrame, grouped_attempts) -> List[Dict[str, float]]:
    points: List[Dict[str, float]] = []
    if pose_df.empty or not grouped_attempts:
        return points
    for attempt in grouped_attempts:
        release_frame = int(attempt.peak_frame)
        rows = pose_df[pose_df["frame_index"] == release_frame]
        if rows.empty:
            continue
        row = rows.iloc[0]
        side = attempt.shooting_side if attempt.shooting_side in ("left", "right") else "right"
        wx = row.get(f"{side}_wrist_x")
        wy = row.get(f"{side}_wrist_y")
        if pd.isna(wx) or pd.isna(wy):
            continue
        points.append(
            {
                "shot_id": float(attempt.shot_id),
                "frame_index": float(release_frame),
                "x": float(wx),
                "y": float(wy),
            }
        )
    return points


def _hoop_detection_clusters(hoops: pd.DataFrame, frame_w: int) -> List[pd.DataFrame]:
    clusters: List[List[int]] = []
    max_dist = max(55.0, frame_w * 0.085)
    sorted_hoops = hoops.sort_values("confidence", ascending=False)
    for idx, row in sorted_hoops.iterrows():
        cx = float(row["cx"])
        cy = float(row["cy"])
        best_cluster = None
        best_dist = None
        for cidx, members in enumerate(clusters):
            member_rows = hoops.loc[members]
            mcx = float(member_rows["cx"].median())
            mcy = float(member_rows["cy"].median())
            dist = float(((cx - mcx) ** 2 + (cy - mcy) ** 2) ** 0.5)
            if dist <= max_dist and (best_dist is None or dist < best_dist):
                best_cluster = cidx
                best_dist = dist
        if best_cluster is None:
            clusters.append([idx])
        else:
            clusters[best_cluster].append(idx)
    return [hoops.loc[members].copy() for members in clusters]


def score_hoop_cluster(
    cluster: pd.DataFrame,
    release_points: List[Dict[str, float]],
    frame_w: int,
    frame_h: int,
) -> float:
    cx = float(cluster["cx"].median())
    cy = float(cluster["cy"].median())
    width = float(cluster["width"].median())
    confidence = float(cluster["confidence"].mean())
    count_score = min(1.0, len(cluster) / 12.0)
    conf_score = min(1.0, max(0.0, confidence))
    size_score = 1.0 - min(1.0, abs(width - frame_w * 0.09) / max(frame_w * 0.12, 1.0))
    position_score = 1.0 - min(1.0, abs((cy / max(frame_h, 1)) - 0.34) / 0.34)

    geometry_score = 0.45
    distance_score = 0.45
    if release_points:
        margin = frame_w * 0.035
        right = sum(1 for pt in release_points if cx > pt["x"] + margin)
        left = sum(1 for pt in release_points if cx < pt["x"] - margin)
        geometry_score = max(right, left) / len(release_points)

        distances = [abs(cx - pt["x"]) for pt in release_points]
        median_dist = float(pd.Series(distances).median())
        ideal_dist = max(35.0, frame_w * 0.085)
        distance_score = float(
            np.exp(-abs(np.log((median_dist + 1.0) / (ideal_dist + 1.0))))
        )

    return (
        geometry_score * 0.28
        + distance_score * 0.36
        + conf_score * 0.16
        + count_score * 0.08
        + size_score * 0.06
        + position_score * 0.06
    )


def select_detected_hoop_box(
    detections_df: pd.DataFrame,
    pose_df: pd.DataFrame,
    grouped_attempts,
    frame_w: int,
    frame_h: int,
) -> Optional[Dict[str, float]]:
    if detections_df.empty or "class_name" not in detections_df.columns:
        return None
    hoops = detections_df[
        detections_df["class_name"].str.lower().isin(("hoop", "rim", "basket"))
    ].copy()
    if len(hoops) < 2:
        return None
    release_points = release_points_from_pose(pose_df, grouped_attempts)
    clusters = _hoop_detection_clusters(hoops, frame_w)
    if not clusters:
        return None
    ranked = sorted(
        clusters,
        key=lambda c: score_hoop_cluster(c, release_points, frame_w, frame_h),
        reverse=True,
    )
    selected = ranked[0]
    score = score_hoop_cluster(selected, release_points, frame_w, frame_h)
    return {
        "x1": float(selected["x1"].median()),
        "y1": float(selected["y1"].median()),
        "x2": float(selected["x2"].median()),
        "y2": float(selected["y2"].median()),
        "confidence": float(selected["confidence"].mean()),
        "selection_score": float(score),
        "support_count": float(len(selected)),
        "raw_hoop_detections": float(len(hoops)),
    }


def detections_for_outcome_with_selected_hoop(
    detections_df: pd.DataFrame,
    selected_hoop_box: Optional[Dict[str, float]],
    grouped_attempts,
    fps: float,
    hoop_detection_method: str,
) -> pd.DataFrame:
    if (
        selected_hoop_box is None
        or hoop_detection_method != "auto_rim_fallback"
        or detections_df.empty
    ):
        return detections_df
    rows = detections_df[
        ~detections_df["class_name"].str.lower().isin(("hoop", "rim", "basket"))
    ].copy()
    x1 = float(selected_hoop_box["x1"])
    y1 = float(selected_hoop_box["y1"])
    x2 = float(selected_hoop_box["x2"])
    y2 = float(selected_hoop_box["y2"])
    width = x2 - x1
    height = y2 - y1
    conf = min(0.75, max(0.35, float(selected_hoop_box.get("confidence", 0.6))))
    hoop_rows = []
    for attempt in grouped_attempts:
        for fi in (int(attempt.start_frame), int(attempt.peak_frame), int(attempt.end_frame)):
            hoop_rows.append(
                {
                    "frame_index": fi,
                    "time_sec": round(fi / fps if fps > 0 else 0.0, 3),
                    "class_name": "hoop",
                    "confidence": round(conf, 4),
                    "x1": round(x1, 2),
                    "y1": round(y1, 2),
                    "x2": round(x2, 2),
                    "y2": round(y2, 2),
                    "cx": round(x1 + width / 2.0, 2),
                    "cy": round(y1 + height / 2.0, 2),
                    "width": round(width, 2),
                    "height": round(height, 2),
                }
            )
    if hoop_rows:
        rows = pd.concat([rows, pd.DataFrame(hoop_rows)], ignore_index=True)
    return rows
