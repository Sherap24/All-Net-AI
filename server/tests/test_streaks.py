"""The streak rule: a 10-shot session keeps it, a closed ring banks a rest day (up to 2), a missed day spends one."""

from __future__ import annotations

from datetime import date

from server.app.streaks import compute_streak, parse_goal

# December 2026 from the design's data model: attempts per session, by day.
DECEMBER = {
    1: [34], 2: [52], 3: [41], 5: [38], 6: [55], 7: [22], 9: [48], 10: [30], 11: [26],
    14: [44], 15: [44], 16: [12], 18: [50], 19: [36], 20: [58], 22: [41], 23: [40], 24: [32, 56],
}


def month(upto, evening=True):
    out = []
    for d, sessions in DECEMBER.items():
        if d > upto:
            continue
        for i, n in enumerate(sessions):
            if d == 24 and i == 1 and not evening:
                continue
            out.append((date(2026, 12, d), n))
    return out


def test_the_december_month():
    before = compute_streak(month(23), 50, date(2026, 12, 24))
    assert (before.days, before.rest_days, before.kept_today) == (6, 1, False)
    morning = compute_streak(month(24, evening=False), 50, date(2026, 12, 24))
    assert (morning.days, morning.rest_days, morning.kept_today) == (7, 1, True)
    evening = compute_streak(month(24), 50, date(2026, 12, 24))
    assert (evening.days, evening.rest_days, evening.best) == (7, 2, 11)


def test_nine_shots_do_not_keep_it_and_today_stays_open():
    sessions = [(date(2026, 12, 1), 20), (date(2026, 12, 2), 9)]
    assert compute_streak(sessions, 50, date(2026, 12, 2)).days == 1
    assert compute_streak(sessions, 50, date(2026, 12, 3)).days == 0
    # Two sessions of 6 close a 10-shot ring but keep nothing.
    split = [(date(2026, 12, 2), 6), (date(2026, 12, 2), 6)]
    assert compute_streak(split, 30, date(2026, 12, 2)).days == 0


def test_rest_days_cap_at_two():
    big = [(date(2026, 12, d), 60) for d in (1, 2, 3)]
    assert compute_streak(big, 50, date(2026, 12, 3)).rest_days == 2
    assert compute_streak(big, 50, date(2026, 12, 6)).days == 5  # days 4 and 5 covered, today open
    later = compute_streak(big, 50, date(2026, 12, 7))
    assert (later.days, later.best, later.rest_days) == (0, 5, 0)
    assert compute_streak([], 50, date(2026, 12, 7)).days == 0


def test_goal_falls_back_to_50():
    assert [parse_goal(g) for g in ("30", "100", None, "", "7", "x", "50.5")] == [30, 100, 50, 50, 50, 50, 50]


def test_short_sessions_that_close_the_ring_keep_the_day():
    today = date(2026, 12, 24)
    nines = [(date(2026, 12, 23), 9)] * 4
    assert compute_streak(nines, 30, today).days == 1
    assert compute_streak(nines, 30, today).rest_days == 1
    assert compute_streak(nines, 50, today).days == 0
    assert compute_streak([(today, 9)] * 4, 30, today).kept_today
