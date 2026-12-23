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

/**
 * Totals for a session from its shot list, plus shots the player reported that the app never
 * detected. Those are only in the server's totals, so they are carried over from `server` as the
 * difference to what the shot list said when it was loaded.
 */
export function sessionStats(shots: Judgeable[], server: SessionStats | null, loaded: Judgeable[] = shots) {
  const now = computeStats(shots);
  if (!server) return now;
  const then = computeStats(loaded);
  const made = now.made + Math.max(0, server.made - then.made);
  const missed = now.missed + Math.max(0, server.missed - then.missed);
  const judged = made + missed;
  return {
    ...now,
    attempts: now.attempts + Math.max(0, server.attempts - then.attempts),
    made,
    missed,
    judged,
    make_pct: judged ? (100 * made) / judged : null,
  };
}
