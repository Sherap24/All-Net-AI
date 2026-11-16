from dataclasses import dataclass

import pandas as pd

from src.vision.hoop_selection import select_detected_hoop_box


@dataclass
class _Attempt:
    shot_id: int
    peak_frame: int
    shooting_side: str
    start_frame: int = 0
    end_frame: int = 0


def _hoop_rows(cx: float, cy: float, count: int, confidence: float):
    rows = []
    for i in range(count):
        x1 = cx - 35
        x2 = cx + 35
        y1 = cy - 25
        y2 = cy + 25
        rows.append(
            {
                "frame_index": i,
                "time_sec": i / 30.0,
                "class_name": "hoop",
                "confidence": confidence,
                "x1": x1,
                "y1": y1,
                "x2": x2,
                "y2": y2,
                "cx": cx,
                "cy": cy,
                "width": x2 - x1,
                "height": y2 - y1,
            }
        )
    return rows


def test_select_detected_hoop_box_prefers_release_consistent_cluster():
    detections = pd.DataFrame(
        _hoop_rows(cx=290, cy=132, count=40, confidence=0.70)
        + _hoop_rows(cx=555, cy=189, count=8, confidence=0.68)
    )
    attempts = [
        _Attempt(1, 10, "right"),
        _Attempt(2, 20, "right"),
        _Attempt(3, 30, "left"),
        _Attempt(4, 40, "left"),
    ]
    pose = pd.DataFrame(
        [
            {"frame_index": 10, "right_wrist_x": 490, "right_wrist_y": 165},
            {"frame_index": 20, "right_wrist_x": 510, "right_wrist_y": 160},
            {"frame_index": 30, "left_wrist_x": 520, "left_wrist_y": 155},
            {"frame_index": 40, "left_wrist_x": 516, "left_wrist_y": 196},
        ]
    )

    selected = select_detected_hoop_box(detections, pose, attempts, 848, 478)

    assert selected is not None
    assert 520 <= selected["x1"] <= 530
    assert selected["support_count"] == 8.0
    assert selected["raw_hoop_detections"] == 48.0
