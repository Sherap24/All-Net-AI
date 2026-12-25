/** Pure geometry for the goal ring, kept apart so Node tests can load it. */

/** Share of the goal reached, 0 to 1. */
export function goalFraction(attempts: number, goal: number): number {
  if (!goal || goal <= 0) return 0;
  return Math.max(0, Math.min(1, attempts / goal));
}

/** Lit ticks out of `ticks`. Any attempt lights at least one, and only a closed ring lights them all. */
export function litTicks(attempts: number, goal: number, ticks: number): number {
  const f = goalFraction(attempts, goal);
  if (f >= 1) return ticks;
  if (f <= 0) return 0;
  return Math.max(1, Math.min(ticks - 1, Math.floor(f * ticks)));
}

/** One "M x y L x y" segment per tick, clockwise from 12 o'clock, for a ring `size` across. */
export function ringTicks(size: number, ticks: number, length = 14, inset = 4): string[] {
  const c = size / 2;
  const outer = c - inset;
  const inner = outer - length;
  return Array.from({ length: ticks }, (_, i) => {
    const a = (i / ticks) * Math.PI * 2 - Math.PI / 2;
    const cos = Math.cos(a);
    const sin = Math.sin(a);
    const f = (n: number) => n.toFixed(2);
    return `M${f(c + cos * inner)} ${f(c + sin * inner)}L${f(c + cos * outer)} ${f(c + sin * outer)}`;
  });
}
