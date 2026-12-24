"""Ball-first shot attempts: a shot is a ball that arrives above the rim.

An attempt opens when the tracked ball is seen above the rim-top line within
reach of the rim. The release is then searched back in time along the ball's
own path: the hand pushes the ball up faster and faster, and gravity slows it
from the moment it leaves the hand, so the release is the end of the fastest
part of the final rise. Pose, when present, names the shooting hand and sharpens
the release to the frame the ball leaves that wrist; a missing or wrong pose
cannot add or remove a shot, or move its release by more than a fifth of a second.

Distances are in rim widths and times in seconds, so nothing depends on the
video's size or frame rate.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from src.analysis.ball_tracker import BALL_CLASSES
from src.analysis.pose_metrics import POSE_ATTEMPT_NOTE
from src.analysis.shot_detector import (
    ATTEMPT_SOURCE_BALL,
    GroupedShotAttempt,
    ShotCandidate,
)
from src.vision.hoop_zones import EXPECTED_BALL_TO_RIM_RATIO
from src.vision.pose_tracker import VISIBILITY_MIN

# How far beside the rim's centre a ball above the rim-top line still counts as
# a shot (0.9 m). Wider than the rim so that airballs and backboard shots count.
RIM_REACH_RIM_WIDTHS = 2.0
# A shot's rise is at least this long (0.45 m). Shorter ones are bounces on the
# rim or jitter, and a "ball" that never moves this far around its rim visit is
# a false detection fixed on the hoop.
MIN_TRAVEL_RIM_WIDTHS = 1.0
# Slower than this (0.23 m/s) the ball is being held, not rising.
RISING_RIM_WIDTHS_PER_SEC = 0.5
# After a visit, the ball must be seen this far below the rim (0.45 m) before
# the next visit can be another shot. Rattles on the rim stay one shot.
REARM_DROP_RIM_WIDTHS = 1.0
# Longest flight searched for the release.
MAX_LOOKBACK_SEC = 2.0
# The ball's path is followed across unseen stretches up to this long.
MAX_PATH_GAP_SEC = 0.25
# Fastest believable ball, about 20 m/s at the rim's depth. Steps faster than
# this jump to another ball or a false detection.
MAX_BALL_SPEED_RIM_WIDTHS_PER_SEC = 45.0
# Speed is the slope of a line fitted over this long on each side of a frame.
SPEED_HALF_WINDOW_SEC = 0.05
# The release is the last frame at which the ball still rises at this share of
# the rise's top speed. Below 1.0 so that jitter in the slope cannot pick an
# earlier frame of a steady push.
RELEASE_SPEED_SHARE = 0.9
# A rise that starts from a fall at least this fast (share of the rise's top
# speed) is a bounce off the floor, not a push by a hand.
BOUNCE_FALL_SHARE = 0.5
BOUNCE_LOOKBACK_SEC = 0.15
# The shooting hand is the last one on the ball: its wrist comes closest, and
# within this distance, over this long on each side of the release. Measured in
# ball diameters because the shooter may be far nearer the camera than the rim.
HAND_REACH_BALL_DIAMETERS = 2.0
HAND_HALF_WINDOW_SEC = 0.1
# A held ball's centre is about one ball diameter from the wrist (radius plus
# palm). The release is the last frame within that, near the ball-based one.
HELD_BALL_DIAMETERS = 1.0
HAND_RELEASE_HALF_WINDOW_SEC = 0.2
# With the ball seen in fewer frames than this, silence at the rim says nothing
# and the pose-based attempts are kept.
MIN_BALL_FRAME_SHARE = 0.2

RELEASE_FROM_BALL_SPEED = "ball_speed"
RELEASE_FROM_WRIST = "ball_leaves_wrist"
# The ball was already in flight when it was first seen.
RELEASE_FROM_TRACK_START = "ball_track_start"

SIDE_UNKNOWN = "unknown"

BALL_ATTEMPT_NOTE = (
    "estimated_shot_attempts are balls tracked to the rim; arm motion with no ball at "
    "the rim is not counted. raw_shot_candidates are frame-level pose rule triggers. "
    "Not confirmed makes, misses, or verified shots."
)

Point = Tuple[int, float, float]  # frame, cx, cy


@dataclass
class _BallShot:
    start_frame: int
    release_frame: int
    release_source: str
    release_ball: Tuple[float, float]
    end_frame: int


def _observed(ball_tracks: pd.DataFrame) -> pd.DataFrame:
    if "track_valid" in ball_tracks.columns:
        ball_tracks = ball_tracks[ball_tracks["track_valid"] == 1]
    return ball_tracks.sort_values("frame_index")


class _BallPath:
    """Follows one ball from frame to frame through all ball detections.

    The tracker keeps one detection per frame. When it sat on another ball
    during the release, its track misses the start of the flight although the
    detector saw it, so the path is rebuilt from the detections.
    """

    def __init__(self, track: pd.DataFrame, detections: pd.DataFrame, rim_w: float, fps: float):
        self.max_step = MAX_BALL_SPEED_RIM_WIDTHS_PER_SEC * rim_w / fps
        self.max_gap = max(1, int(round(MAX_PATH_GAP_SEC * fps)))
        # (cx, cy, diameter) of every ball seen in a frame. Track points repeat
        # detections and carry no size, so they come last.
        self.by_frame: Dict[int, List[Tuple[float, float, float]]] = {}
        sources = [track]
        if not detections.empty and "class_name" in detections.columns:
            sources.insert(0, detections[detections["class_name"].str.lower().isin(BALL_CLASSES)])
        default_size = EXPECTED_BALL_TO_RIM_RATIO * rim_w
        for df in sources:
            sizes = df["width"] if "width" in df.columns else [default_size] * len(df)
            for f, x, y, d in zip(df["frame_index"], df["cx"], df["cy"], sizes):
                self.by_frame.setdefault(int(f), []).append((float(x), float(y), float(d)))

    def follow(self, start: Point, last_frame: int) -> List[Point]:
        """Path from ``start`` to ``last_frame`` (either direction), in time order."""
        step = 1 if last_frame >= start[0] else -1
        path = [start]
        for f in range(start[0] + step, last_frame + step, step):
            f0, x0, y0 = path[-1]
            gap = abs(f - f0)
            if gap > self.max_gap:
                break
            options = self.by_frame.get(f)
            if not options:
                continue
            x, y, _ = min(options, key=lambda p: np.hypot(p[0] - x0, p[1] - y0))
            if np.hypot(x - x0, y - y0) <= self.max_step * gap:
                path.append((f, x, y))
        return path if step > 0 else path[::-1]


def _rise_speeds(path: Sequence[Point], fps: float) -> np.ndarray:
    """Upward speed (px/s) at each point; NaN where too few points are near."""
    f = np.array([p[0] for p in path], dtype=float)
    y = np.array([p[2] for p in path])
    half = max(1.0, SPEED_HALF_WINDOW_SEC * fps)
    out = np.full(len(path), np.nan)
    for i in range(len(path)):
        near = np.abs(f - f[i]) <= half
        if near.sum() >= 3:
            out[i] = -np.polyfit((f[near] - f[i]) / fps, y[near], 1)[0]
    return out


def _final_rise(
    path: Sequence[Point], speeds: np.ndarray, rim_i: int, rim_w: float
) -> Optional[Tuple[int, int]]:
    """First and last index of the last real rise that begins before ``rim_i``."""
    rising = speeds > RISING_RIM_WIDTHS_PER_SEC * rim_w  # False where unknown
    hi = rim_i
    while hi + 1 < len(path) and rising[hi + 1]:
        hi += 1
    while hi >= 0:
        while hi >= 0 and not rising[hi]:
            hi -= 1
        lo = hi
        while lo > 0 and rising[lo - 1]:
            lo -= 1
        if hi >= 0 and path[lo][2] - path[hi][2] >= MIN_TRAVEL_RIM_WIDTHS * rim_w:
            return lo, hi
        hi = lo - 1
    return None


def _rim_visits(track: pd.DataFrame, rim: Dict[str, float]) -> List[List[Point]]:
    """Runs of observed ball points above the rim, split where the ball dropped away."""
    rim_w = rim["x2"] - rim["x1"]
    rim_cx = (rim["x1"] + rim["x2"]) / 2.0
    visits: List[List[Point]] = []
    armed = True
    for f, x, y in zip(track["frame_index"], track["cx"], track["cy"]):
        if y > rim["y2"] + REARM_DROP_RIM_WIDTHS * rim_w:
            armed = True
        elif y < rim["y1"] and abs(x - rim_cx) <= RIM_REACH_RIM_WIDTHS * rim_w:
            if armed:
                visits.append([])
                armed = False
            visits[-1].append((int(f), float(x), float(y)))
    return visits


def _shot_from_visit(
    visit: List[Point], path_of: _BallPath, rim_w: float, fps: float, floor_frame: int
) -> Optional[_BallShot]:
    """Find the release behind one rim visit; None when it is not a shot."""
    entry = visit[0]
    lookback = int(round(MAX_LOOKBACK_SEC * fps))
    before = path_of.follow(entry, max(floor_frame, entry[0] - lookback))
    after = path_of.follow(entry, entry[0] + int(round(0.5 * fps)))
    path = before + after[1:]
    xs, ys = [p[1] for p in path], [p[2] for p in path]
    if np.hypot(max(xs) - min(xs), max(ys) - min(ys)) < MIN_TRAVEL_RIM_WIDTHS * rim_w:
        return None

    speeds = _rise_speeds(path, fps)
    rise = _final_rise(path, speeds, len(before) - 1, rim_w)
    if rise is None:
        release_i = start_i = 0
        source = RELEASE_FROM_TRACK_START
    else:
        start_i, end_i = rise
        top = np.nanmax(speeds[start_i : end_i + 1])
        release_i = max(
            i for i in range(start_i, end_i + 1) if speeds[i] >= RELEASE_SPEED_SHARE * top
        )
        seen_from_start = path[release_i][0] - path[0][0] <= SPEED_HALF_WINDOW_SEC * fps
        source = RELEASE_FROM_TRACK_START if seen_from_start else RELEASE_FROM_BALL_SPEED
        recent = path[release_i][0] - BOUNCE_LOOKBACK_SEC * fps
        falls = [
            -s for p, s in zip(path[:release_i], speeds) if p[0] >= recent and np.isfinite(s)
        ]
        if falls and max(falls) >= BOUNCE_FALL_SHARE * top:
            return None
    return _BallShot(
        start_frame=path[start_i][0],
        release_frame=path[release_i][0],
        release_source=source,
        release_ball=path[release_i][1:],
        # A shooter close to the camera can hold the ball above the rim line
        # before letting go, so the visit may begin before the release.
        end_frame=max(entry[0], path[release_i][0]),
    )


def _wrist_ball_gaps(
    pose_df: pd.DataFrame, path_of: _BallPath, shot: _BallShot, side: str, half: float
) -> List[Tuple[int, float, float, float, float]]:
    """(frame, wrist-ball distance px, ball diameter, ball x, ball y) near the release."""
    cols = ["frame_index", f"{side}_wrist_x", f"{side}_wrist_y", f"{side}_wrist_vis"]
    if not set(cols) <= set(pose_df.columns):
        return []
    rows = pose_df[(pose_df["frame_index"] - shot.release_frame).abs() <= half]
    out = []
    for f, wx, wy, vis in rows[cols].itertuples(index=False):
        balls = path_of.by_frame.get(int(f))
        if not balls or pd.isna(wx) or pd.isna(wy) or not vis >= VISIBILITY_MIN:
            continue
        x, y, d = min(balls, key=lambda b: np.hypot(b[0] - wx, b[1] - wy))
        out.append((int(f), float(np.hypot(x - wx, y - wy)), d, x, y))
    return sorted(out)


def _refine_with_pose(
    pose_df: Optional[pd.DataFrame], path_of: _BallPath, shot: _BallShot, fps: float
) -> str:
    """Name the shooting hand and move the release to the frame the ball leaves it.

    Returns the side; ``shot`` keeps its ball-based release when the hand is not
    seen both holding the ball and empty.
    """
    if pose_df is None or pose_df.empty:
        return SIDE_UNKNOWN
    best: Tuple[float, str] = (HAND_REACH_BALL_DIAMETERS, SIDE_UNKNOWN)
    for side in ("left", "right"):
        gaps = _wrist_ball_gaps(pose_df, path_of, shot, side, HAND_HALF_WINDOW_SEC * fps)
        if gaps:
            best = min(best, (min(g[1] / g[2] for g in gaps), side))
    side = best[1]
    if side == SIDE_UNKNOWN or shot.release_source != RELEASE_FROM_BALL_SPEED:
        return side
    gaps = _wrist_ball_gaps(pose_df, path_of, shot, side, HAND_RELEASE_HALF_WINDOW_SEC * fps)
    held = [g for g in gaps if g[1] <= HELD_BALL_DIAMETERS * g[2]]
    left = [g for g in gaps if held and g[0] > held[-1][0]]
    # Only when the hand is seen empty right after; pose often drops out here.
    if left and left[0][0] - held[-1][0] <= max(1.0, SPEED_HALF_WINDOW_SEC * fps):
        shot.release_frame = held[-1][0]
        shot.release_ball = held[-1][3:]
        shot.release_source = RELEASE_FROM_WRIST
        shot.start_frame = min(shot.start_frame, shot.release_frame)
        shot.end_frame = max(shot.end_frame, shot.release_frame)
    return side


def ball_first_attempts(
    ball_tracks: pd.DataFrame,
    detections: pd.DataFrame,
    rim: Dict[str, float],
    fps: float,
    pose_df: Optional[pd.DataFrame] = None,
    candidates: Sequence[ShotCandidate] = (),
) -> List[GroupedShotAttempt]:
    """Shot attempts from the ball's visits to the rim, in time order.

    ``peak_frame`` is the release, ``end_frame`` the frame the ball reached the
    rim area. Pose candidates between start and end fill the confidence and elbow
    columns, which stay empty when there are none, and name the shooting hand
    when no wrist was seen near the ball.
    """
    if fps <= 0:
        return []
    rim_w = float(rim["x2"] - rim["x1"])
    track = _observed(ball_tracks)
    path_of = _BallPath(track, detections, rim_w, fps)

    attempts: List[GroupedShotAttempt] = []
    floor_frame = 0
    for visit in _rim_visits(track, rim):
        shot = _shot_from_visit(visit, path_of, rim_w, fps, floor_frame)
        # The next shot's path must not reach back into this visit.
        floor_frame = visit[-1][0] + 1
        if shot is None:
            continue
        side = _refine_with_pose(pose_df, path_of, shot, fps)
        near = [c for c in candidates if shot.start_frame <= c.frame_index <= shot.end_frame]
        if side == SIDE_UNKNOWN and near:
            side = max(near, key=lambda c: c.confidence).side
        elbows = [c.elbow_angle for c in near if c.elbow_angle is not None]
        attempts.append(
            GroupedShotAttempt(
                shot_id=len(attempts) + 1,
                start_frame=shot.start_frame,
                peak_frame=shot.release_frame,
                end_frame=shot.end_frame,
                start_time_sec=shot.start_frame / fps,
                end_time_sec=shot.end_frame / fps,
                duration_sec=(shot.end_frame - shot.start_frame) / fps,
                shooting_side=side,
                max_confidence=max((c.confidence for c in near), default=None),
                average_confidence=(
                    sum(c.confidence for c in near) / len(near) if near else None
                ),
                max_elbow_angle=max(elbows, default=None),
                upward_wrist_motion=any(c.upward_wrist_motion for c in near),
                arm_extended=any(c.arm_extended for c in near),
                candidate_count=len(near),
                notes=(
                    f"ball seen above the rim at frame {visit[0][0]}; "
                    + (
                        "ball already in flight when first seen, release not observed"
                        if shot.release_source == RELEASE_FROM_TRACK_START
                        else "release from the ball's rise"
                    )
                ),
                attempt_source=ATTEMPT_SOURCE_BALL,
                release_source=shot.release_source,
                rim_frame=visit[0][0],
                release_ball_x=shot.release_ball[0],
                release_ball_y=shot.release_ball[1],
            )
        )
    return attempts


def resolve_shot_attempts(
    pose_attempts: List[GroupedShotAttempt],
    ball_tracks: pd.DataFrame,
    detections: pd.DataFrame,
    rim: Optional[Dict[str, float]],
    fps: float,
    total_frames: int,
    ball_detection_method: str,
    pose_df: Optional[pd.DataFrame] = None,
    candidates: Sequence[ShotCandidate] = (),
) -> Tuple[List[GroupedShotAttempt], str]:
    """Choose ball-first or pose attempts for the session; returns them and a note.

    "No ball at the rim" means "no shot" only when the ball could have been
    seen there. The pose attempts are kept unchanged when there is no confirmed
    rim, no trained ball detector (colour alone rarely finds the ball at the
    rim), or the ball was seen in too few frames.
    """
    observed = len(_observed(ball_tracks)) if not ball_tracks.empty else 0
    if rim is None or rim["x2"] <= rim["x1"] or fps <= 0:
        missing = "no confirmed rim"
    elif ball_detection_method in ("none", "orange_hsv_fallback"):
        missing = "no trained ball detector"
    elif observed == 0 or observed < MIN_BALL_FRAME_SHARE * total_frames:
        missing = f"ball seen in only {observed} of {total_frames} frames"
    else:
        attempts = ball_first_attempts(ball_tracks, detections, rim, fps, pose_df, candidates)
        return attempts, BALL_ATTEMPT_NOTE
    return pose_attempts, f"{POSE_ATTEMPT_NOTE} Ball-first detection not used: {missing}."
