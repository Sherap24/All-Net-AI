// Which shot comes next in film review. Pure, so it can be tested in Node.

/**
 * The next shot without a call: first the ones after `from`, then any earlier one the player has
 * not already skipped. Returns -1 when there is nothing left to show in this pass.
 */
export function nextIndex(ids: number[], called: ReadonlySet<number>, skipped: ReadonlySet<number>, from: number): number {
  for (let i = from + 1; i < ids.length; i++) if (!called.has(ids[i])) return i;
  for (let i = 0; i < from; i++) if (!called.has(ids[i]) && !skipped.has(ids[i])) return i;
  return -1;
}
