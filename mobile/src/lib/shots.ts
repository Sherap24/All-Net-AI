import type { Shot } from '../api/types';
import { isPending } from './stats';

/** Shots the app could not call and the player has not called yet. */
export function needsCall(shots: Shot[]): Shot[] {
  return shots.filter(isPending);
}
