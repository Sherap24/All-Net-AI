import { requireOptionalNativeModule } from 'expo';
import { ACROSS, LOOK_FPS, MIN_SCORE, type ShotReader, SIDE } from './look';
import type { Rim } from './model';
import type { Area } from './reader';

interface Native {
  hasBallModel?(): boolean;
  openShot(path: string, area: number[], from: number, to: number, fps: number, side: number, across: number, rim: number[]): Promise<{ id: number; times: number[] }>;
  findBalls(id: number, moments: number[], least: number): Promise<number[]>;
  closeShot(id: number): Promise<void>;
  closeBallModel(): Promise<void>;
}
const native = requireOptionalNativeModule<Native>('RimScan');

/** Whether this copy of the app has the ball detector. Without it the player calls every shot. */
export const canCall: boolean = (() => {
  try {
    return native?.hasBallModel?.() ?? false;
  } catch {
    return false;
  }
})();

/** `rim` is where the rim is at the time `rimAt`. The area is around it, and moves with it. */
export async function openShot(uri: string, area: Area, from: number, to: number, rim: Rim, rimAt: number): Promise<ShotReader & { close(): void }> {
  if (!native) throw new Error('unsupported');
  const { id, times } = await native.openShot(decodeURIComponent(uri.replace(/^file:\/\//, '')), [area.x, area.y, area.w, area.h], from, to, LOOK_FPS, SIDE, ACROSS, [rim.x, rim.y, rim.r, rimAt]);
  return {
    times,
    find: (moments) => native.findBalls(id, moments, MIN_SCORE),
    close: () => void native.closeShot(id).catch(() => {}),
  };
}

/** Gives back the memory the detector uses. */
export const closeModel = (): void => void native?.closeBallModel().catch(() => {});
