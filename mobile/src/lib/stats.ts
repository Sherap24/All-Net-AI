import type { CorrectionLabel, FinalOutcome, Outcome, SessionStats } from '../api/types';

export interface Judgeable {
  outcome: Outcome;
  correction: CorrectionLabel | null;
}

/** The player's call wins over the app's. "Can't tell" leaves the shot uncertain. */
export function finalOutcome(s: Judgeable): FinalOutcome {
  if (s.correction === 'cant_tell') return 'uncertain';
  return s.correction ?? s.outcome;
}

/** Still waiting for the player: the app could not call it and nobody has answered yet. */
export function isPending(s: Judgeable): boolean {
  return s.outcome === 'uncertain' && s.correction == null;
}

/**
 * Session totals, using the same rules as the server (server/app/results.py):
 * false attempts are dropped, uncertain shots are never counted as misses, and
 * make % is null (not 0) while nothing has been judged.
 */
export function computeStats(shots: Judgeable[]): SessionStats & { pending: number } {
  const finals = shots.map(finalOutcome);
  const made = finals.filter((o) => o === 'made').length;
  const missed = finals.filter((o) => o === 'missed').length;
  const judged = made + missed;
  return {
    attempts: finals.filter((o) => o !== 'not_a_shot').length,
    made,
    missed,
    uncertain: finals.filter((o) => o === 'uncertain').length,
    judged,
    make_pct: judged ? (100 * made) / judged : null,
    corrected: shots.filter((s) => s.correction != null).length,
    pending: shots.filter(isPending).length,
  };
}
