"""Streak and rest-day rules. Keep them the same as mobile/src/lib/streak.ts and mobile/scripts/mock-api.mjs.

- A day keeps the streak when it has one session of ``KEEP_SHOTS`` or more attempts. Attempts, not makes: make
  detection is still in beta, so a wrong call can never cost a streak.
- The daily goal (attempts that day) is a separate ring. Closing it banks a rest day, up to ``REST_MAX``, and keeps
  the day too, even when it was shot in sessions shorter than ``KEEP_SHOTS``.
- A missed day spends a banked rest day while a streak is running. It keeps the streak and counts as one of its days.
- Today never breaks the streak: it is still open.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Dict, Iterable, Tuple

KEEP_SHOTS = 10
REST_MAX = 2
GOAL_OPTIONS = (30, 50, 100)
DEFAULT_GOAL = 50


@dataclass
class Streak:
    days: int = 0
    best: int = 0
    rest_days: int = 0
    kept_today: bool = False


def parse_goal(raw) -> int:
    """The player's daily goal. Anything but 30, 50 or 100 means the default, never an error."""
    try:
        n = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_GOAL
    return n if n in GOAL_OPTIONS else DEFAULT_GOAL


def compute_streak(sessions: Iterable[Tuple[date, int]], goal: int, today: date) -> Streak:
    """``sessions`` are (local day, attempts) pairs, one per session."""
    total: Dict[date, int] = {}
    kept = set()
    for day, attempts in sessions:
        if attempts <= 0:
            continue
        total[day] = total.get(day, 0) + attempts
        if attempts >= KEEP_SHOTS or total[day] >= goal:
            kept.add(day)
    out = Streak(kept_today=today in kept)
    if not total:
        return out
    bank = 0
    day = min(total)
    while day <= today:
        if day in kept:
            out.days += 1
            if total[day] >= goal:
                bank = min(REST_MAX, bank + 1)
        elif day == today:
            pass  # still open
        elif out.days > 0 and bank > 0:
            bank -= 1
            out.days += 1
        else:
            out.days = 0
        out.best = max(out.best, out.days)
        day += timedelta(days=1)
    out.rest_days = bank
    return out
