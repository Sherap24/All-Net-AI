import type { ShotReader } from './look';
import type { Rim } from './model';
import type { Area } from './reader';

type Open = (uri: string, area: Area, from: number, to: number, rim: Rim, rimAt: number) => Promise<ShotReader & { close(): void }>;
/** Browsers have no detector. e2e/film-calls.mjs puts a stand-in here, to walk through the screens. */
const stand = (globalThis as { __airballBalls?: Open }).__airballBalls;

export const canCall = stand !== undefined;
export const openShot: Open = (...a) => (stand ? stand(...a) : Promise.reject(new Error('unsupported')));
export const closeModel = (): void => {};
