/**
 * Streak rules. Keep them the same as server/app/streaks.py and scripts/mock-api.mjs.
 *
 * - A day keeps the streak when it has one session of KEEP_SHOTS or more attempts. Attempts, not makes:
 *   make detection is still in beta, so a bad call can never cost a streak.
 * - The daily goal (30, 50 or 100 attempts that day) is a separate ring. Closing it banks a rest day, up to REST_MAX,
 *   and keeps the day too, even when it was shot in sessions shorter than KEEP_SHOTS.
 * - A missed day spends a banked rest day, which keeps the streak going and counts as a day of it.
 * - Today never breaks the streak: it is still open until midnight.
 */
export const KEEP_SHOTS = 10;
export const REST_MAX = 2;

/** goal: ring closed. shot: streak kept. rest: covered by a rest day. none: missed. open: today, not kept yet. */
export type DayState = 'goal' | 'shot' | 'rest' | 'none' | 'open';

export interface StreakSession {
  created_at: string;
  stats: { attempts: number } | null;
}

export interface Streak {
  /** Days in a row, ending today (if kept) or yesterday. */
  days: number;
  best: number;
  /** First and last day key of the best run. */
  bestRange: [string, string] | null;
  /** Rest days banked, 0 to REST_MAX. */
  bank: number;
  /** Today has a session of KEEP_SHOTS or more. */
  keptToday: boolean;
  /** Attempts across today's sessions, toward the ring. */
  today: number;
  /** State of every day from the first session to today. Days before that are absent. */
  states: Map<string, DayState>;
  /** Key of the first day of the current streak, if there is one. */
  start: string | null;
}

/** Local calendar day, yyyy-mm-dd. The same as dayKey in activity.ts, repeated so Node tests can load this file alone. */
function dayKey(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

const addDays = (d: Date, n: number) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);

export function computeStreak(sessions: StreakSession[], goal: number, now: Date = new Date()): Streak {
  const total = new Map<string, number>();
  const kept = new Set<string>();
  let first: Date | null = null;
  for (const s of sessions) {
    const n = s.stats?.attempts ?? 0;
    if (!n) continue;
    const d = new Date(s.created_at);
    if (isNaN(d.getTime())) continue;
    const k = dayKey(d);
    total.set(k, (total.get(k) ?? 0) + n);
    if (n >= KEEP_SHOTS || (total.get(k) ?? 0) >= goal) kept.add(k);
    const day = new Date(d.getFullYear(), d.getMonth(), d.getDate());
    if (!first || day < first) first = day;
  }
  const todayKey = dayKey(now);
  const states = new Map<string, DayState>();
  let days = 0;
  let best = 0;
  let bestRange: [string, string] | null = null;
  let bank = 0;
  let start: string | null = null;
  const end = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  for (let d = first; d && d <= end; d = addDays(d, 1)) {
    const k = dayKey(d);
    if (kept.has(k)) {
      days += 1;
      if (days === 1) start = k;
      const closed = (total.get(k) ?? 0) >= goal;
      if (closed) bank = Math.min(REST_MAX, bank + 1);
      states.set(k, closed ? 'goal' : 'shot');
    } else if (k === todayKey) {
      states.set(k, 'open');
    } else if (days > 0 && bank > 0) {
      bank -= 1;
      days += 1;
      states.set(k, 'rest');
    } else {
      days = 0;
      start = null;
      states.set(k, 'none');
    }
    if (days > best && start) {
      best = days;
      bestRange = [start, k];
    }
  }
  return { days, best, bestRange, bank, keptToday: kept.has(todayKey), today: total.get(todayKey) ?? 0, states, start };
}

/** "4 more to tie your best (11), 5 to beat it", or what keeps the streak going today. */
export function streakLine(s: Streak): string {
  if (!s.keptToday) {
    if (!s.days) return `Shoot ${KEEP_SHOTS} in one session to start one`;
    return `Shoot ${KEEP_SHOTS} today to make it ${s.days + 1}`;
  }
  if (s.days >= s.best) return s.days > 1 ? 'Your best streak yet' : 'Come back tomorrow for day 2';
  const tie = s.best - s.days;
  return `${tie} more to tie your best (${s.best}), ${tie + 1} to beat it`;
}

/** The line under the ring. */
export function ringLine(s: Pick<Streak, 'keptToday' | 'today'>, goal: number): string {
  const left = goal - s.today;
  if (left <= 0) return s.today > goal ? `Ring closed. ${s.today} of ${goal} today.` : 'Ring closed. Rest day banked.';
  if (s.today === 0) return `New day. ${goal} shots closes today's ring.`;
  if (s.keptToday) return `${left} to close the ring. Streak's already safe.`;
  return `${left} to close the ring.`;
}

export function restLine(s: Pick<Streak, 'bank'>): string {
  return s.bank >= REST_MAX ? `You have ${REST_MAX} of ${REST_MAX}. A missed day uses one.` : `Close the ring to bank another (max ${REST_MAX})`;
}
