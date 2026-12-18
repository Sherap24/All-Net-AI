import type { Shot } from '../api/types';

/** Shots the app could not call and the player has not called yet. */
export function needsCall(shots: Shot[]): Shot[] {
  return shots.filter((s) => s.final_outcome === 'uncertain' && !s.correction);
}
