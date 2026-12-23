/** Delay before retry number `failures` (0 = first), doubling from `base` up to `max` ms. */
export function nextDelay(base: number, failures: number, max = 30000): number {
  return Math.min(max, base * 2 ** Math.min(Math.max(0, failures), 16));
}
