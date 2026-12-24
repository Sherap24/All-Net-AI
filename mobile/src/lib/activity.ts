import type { SessionSummary, TrendPoint } from '../api/types';

/** Shots a day that keep the streak going. Counted as attempts, not makes, while make
 *  detection is still in beta: a player should never miss a goal because we missed a make. */

/** Local calendar day, yyyy-mm-dd. */
export function dayKey(d: Date): string {
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${d.getFullYear()}-${m}-${day}`;
}

export interface DayTotals {
  attempts: number;
  made: number;
}

/** Attempts and makes per local day, from analysed sessions. */
export function totalsByDay(sessions: Array<Pick<SessionSummary, 'created_at' | 'stats'>>): Map<string, DayTotals> {
  const out = new Map<string, DayTotals>();
  for (const s of sessions) {
    if (!s.stats) continue;
    const d = new Date(s.created_at);
    if (isNaN(d.getTime())) continue;
    const k = dayKey(d);
    const prev = out.get(k) ?? { attempts: 0, made: 0 };
    out.set(k, { attempts: prev.attempts + s.stats.attempts, made: prev.made + s.stats.made });
  }
  return out;
}

export function totalsFromTrends(points: TrendPoint[]): Map<string, DayTotals> {
  return totalsByDay(points.map((p) => ({ created_at: p.date, stats: { attempts: p.attempts, made: p.made } as SessionSummary['stats'] })));
}

/** Monday-first week containing `today`. */
export function weekOf(today: Date): Date[] {
  const start = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  const offset = (start.getDay() + 6) % 7; // Monday = 0
  start.setDate(start.getDate() - offset);
  return Array.from({ length: 7 }, (_, i) => new Date(start.getFullYear(), start.getMonth(), start.getDate() + i));
}

/** The last `n` days, oldest first, ending with `today`. */
export function lastDays(today: Date, n: number): Date[] {
  return Array.from({ length: n }, (_, i) => new Date(today.getFullYear(), today.getMonth(), today.getDate() - (n - 1 - i)));
}

/** Cells for a Monday-first month grid: null for the blanks before day 1. */
export function monthGrid(year: number, month: number): Array<Date | null> {
  const first = new Date(year, month, 1);
  const lead = (first.getDay() + 6) % 7;
  const days = new Date(year, month + 1, 0).getDate();
  return [...Array(lead).fill(null), ...Array.from({ length: days }, (_, i) => new Date(year, month, i + 1))];
}
