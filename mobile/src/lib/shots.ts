import type { Shot } from '../api/types';

/** Shots the app could not call and the player has not called yet. */
export function needsCall(shots: Shot[]): Shot[] {
  return shots.filter((s) => s.final_outcome === 'uncertain' && !s.correction);
}

/**
 * A short, plain-language line on why the model could not call a shot.
 * The pipeline's reasons are technical ("uncertain: insufficient valid ball track near hoop"),
 * so we map them to a few player-facing phrases and never show the raw text.
 */
export function friendlyReason(reason: string | null | undefined): string {
  const r = (reason ?? '').toLowerCase();
  if (r.includes('release') || r.includes('not linked')) return "We couldn't match the ball to your release.";
  if (r.includes('hoop') && !r.includes('track')) return "We couldn't see the hoop clearly.";
  if (r.includes('track') || r.includes('ball')) return 'We lost sight of the ball near the rim.';
  return 'This one was too close for us to call.';
}
