import type { Shot } from '../api/types';

export interface Half {
  made: number;
  judged: number;
}

/** Splits the real attempts in two by order, and counts judged shots in each. Null if either half has none. */
export function halves(shots: Array<Pick<Shot, 'final_outcome'>>): [Half, Half] | null {
  const real = shots.filter((s) => s.final_outcome !== 'not_a_shot');
  const mid = Math.ceil(real.length / 2);
  const count = (list: typeof real): Half => {
    const made = list.filter((s) => s.final_outcome === 'made').length;
    return { made, judged: made + list.filter((s) => s.final_outcome === 'missed').length };
  };
  const a = count(real.slice(0, mid));
  const b = count(real.slice(mid));
  return a.judged && b.judged ? [a, b] : null;
}

/** The most makes in a row. Shots without a call neither count nor break the run. */
export function bestRun(calls: Array<'made' | 'missed' | null>): number {
  let best = 0;
  let run = 0;
  for (const c of calls) {
    if (c === null) continue;
    run = c === 'made' ? run + 1 : 0;
    best = Math.max(best, run);
  }
  return best;
}

export function judgedLine(made: number, judged: number): string {
  if (!judged) return 'No shots judged yet.';
  return `${made} of ${judged} judged ${judged === 1 ? 'shot' : 'shots'} went in`;
}

/** The short form for rows: "17 of 29 judged went in". */
export function judgedShort(made: number, judged: number): string {
  if (!judged) return 'No shots judged yet';
  return `${made} of ${judged} judged went in`;
}
