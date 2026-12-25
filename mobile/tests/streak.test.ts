import assert from 'node:assert/strict';
import { test } from 'node:test';
import { dayKey } from '../src/lib/activity.ts';
import { computeStreak, ringLine, streakLine, type StreakSession } from '../src/lib/streak.ts';

// December 2026 from the design's data model: attempts per session, by day.
const DECEMBER: Record<number, number[]> = {
  1: [34], 2: [52], 3: [41], 5: [38], 6: [55], 7: [22], 9: [48], 10: [30], 11: [26],
  14: [44], 15: [44], 16: [12], 18: [50], 19: [36], 20: [58], 22: [41], 23: [40], 24: [32, 56],
};
const at = (day: number, hour: number) => new Date(2026, 11, day, hour).toISOString();
function month(upto: number, evening = true): StreakSession[] {
  const out: StreakSession[] = [];
  for (const [d, list] of Object.entries(DECEMBER)) {
    if (Number(d) > upto) continue;
    list.forEach((n, i) => {
      if (Number(d) === 24 && i === 1 && !evening) return;
      out.push({ created_at: at(Number(d), i ? 18 : 9), stats: { attempts: n } });
    });
  }
  return out;
}
const day = (d: number) => dayKey(new Date(2026, 11, d));

test('a session of 10 keeps the streak, and a closed ring banks a rest day', () => {
  const before = computeStreak(month(23), 50, new Date(2026, 11, 24, 8));
  assert.equal(before.days, 6);
  assert.equal(before.bank, 1);
  assert.equal(before.keptToday, false);
  assert.equal(before.states.get(day(24)), 'open');
  assert.equal(streakLine(before), 'Shoot 10 today to make it 7');
  assert.equal(ringLine(before, 50), "New day. 50 shots closes today's ring.");

  const morning = computeStreak(month(24, false), 50, new Date(2026, 11, 24, 11));
  assert.equal(morning.days, 7);
  assert.equal(morning.bank, 1);
  assert.equal(morning.today, 32);
  assert.equal(streakLine(morning), '4 more to tie your best (11), 5 to beat it');
  assert.equal(ringLine(morning, 50), "18 to close the ring. Streak's already safe.");

  const evening = computeStreak(month(24), 50, new Date(2026, 11, 24, 20));
  assert.equal(evening.days, 7);
  assert.equal(evening.bank, 2);
  assert.equal(evening.today, 88);
  assert.equal(evening.best, 11);
  assert.deepEqual(evening.bestRange, [day(1), day(11)]);
  const rest = [...evening.states].filter(([, s]) => s === 'rest').map(([k]) => k);
  assert.deepEqual(rest, [day(4), day(8), day(21)]);
  assert.equal(evening.states.get(day(24)), 'goal');
  assert.equal(evening.states.get(day(12)), 'none');
});

test('nine shots do not keep the streak, and an open today never breaks it', () => {
  const nine = [{ created_at: at(1, 9), stats: { attempts: 20 } }, { created_at: at(2, 9), stats: { attempts: 9 } }];
  assert.equal(computeStreak(nine, 50, new Date(2026, 11, 2, 20)).days, 1);
  assert.equal(computeStreak(nine, 50, new Date(2026, 11, 3, 9)).days, 0);
  // Two sessions of 6 make 12 shots toward the ring, but neither keeps the streak.
  const split = [{ created_at: at(2, 9), stats: { attempts: 6 } }, { created_at: at(2, 10), stats: { attempts: 6 } }];
  const s = computeStreak(split, 30, new Date(2026, 11, 2, 12));
  assert.equal(s.today, 12);
  assert.equal(s.keptToday, false);
  assert.equal(s.days, 0);
});

test('rest days cap at two and are not spent without a streak', () => {
  const big = [1, 2, 3].map((d) => ({ created_at: at(d, 9), stats: { attempts: 60 } }));
  assert.equal(computeStreak(big, 50, new Date(2026, 11, 3, 12)).bank, 2);
  // Days 4 and 5 are covered, day 6 ends it.
  const later = computeStreak(big, 50, new Date(2026, 11, 7, 12));
  assert.equal(later.states.get(day(4)), 'rest');
  assert.equal(later.states.get(day(5)), 'rest');
  assert.equal(later.states.get(day(6)), 'none');
  assert.equal(later.days, 0);
  assert.equal(later.best, 5);
  assert.equal(computeStreak([], 50).days, 0);
});

test('short sessions that close the ring keep the day and bank a rest day', () => {
  const nines = [9, 9, 9, 9].map((n, i) => ({ created_at: at(23, 9 + i), stats: { attempts: n } }));
  const s = computeStreak(nines, 30, new Date(2026, 11, 24, 8));
  assert.equal(s.days, 1);
  assert.equal(s.bank, 1);
  assert.equal(s.states.get(day(23)), 'goal');
  assert.equal(computeStreak(nines, 50, new Date(2026, 11, 24, 8)).days, 0);
});
