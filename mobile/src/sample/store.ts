import AsyncStorage from '@react-native-async-storage/async-storage';
import type { CorrectionLabel, SessionDetail, Shot } from '../api/types';
import { computeStats, finalOutcome } from '../lib/stats';
import { parseCalls, SampleCalls, withCall } from './corrections';
import data from './shots.json';

/**
 * The sample workout. It is fictional, lives only on this phone, and never touches the API,
 * the player's history, streaks or analytics.
 */
const KEY = 'allnet_sample_calls_v1';
const IDS = data.shots.map((s) => s.id);

export const SAMPLE_ID = 'sample';
export const SAMPLE_TITLE = 'Sample session';

function build(calls: SampleCalls): SessionDetail {
  const shots: Shot[] = data.shots.map((s) => {
    const base = { outcome: s.outcome as Shot['outcome'], correction: calls[s.id] ?? null };
    return {
      shot_id: s.id,
      release_time_s: s.t,
      release_frame: null,
      ...base,
      outcome_confidence: null,
      reason: null,
      final_outcome: finalOutcome(base),
      thumbnail_url: null,
      clip_url: null,
      form: null,
    };
  });
  return {
    id: SAMPLE_ID,
    title: SAMPLE_TITLE,
    created_at: '',
    status: 'done',
    progress: 1,
    error: null,
    duration_s: 672,
    thumbnail_url: null,
    stats: computeStats(shots),
    camera_position: 'side',
    orientation: 'portrait',
    notes: null,
    hoop_confirmed: true,
    raw_video_retained: false,
    insights: [],
    shots,
    annotated_video_url: null,
    locked_features: [],
  };
}

async function read(): Promise<SampleCalls> {
  return parseCalls(await AsyncStorage.getItem(KEY), IDS);
}

// Writes run one after another so two quick taps cannot overwrite each other.
let tail: Promise<unknown> = Promise.resolve();
function serial<T>(fn: () => Promise<T>): Promise<T> {
  const run = tail.then(fn, fn);
  tail = run.catch(() => undefined);
  return run;
}

export const sample = {
  load: async (): Promise<SessionDetail> => build(await read()),
  /** Saves a call (or clears it with null) and returns the whole session as saved. */
  call: (shotId: number, label: CorrectionLabel | null): Promise<SessionDetail> =>
    serial(async () => {
      const next = withCall(await read(), shotId, label);
      await AsyncStorage.setItem(KEY, JSON.stringify(next));
      return build(next);
    }),
  reset: (): Promise<void> => serial(() => AsyncStorage.removeItem(KEY)),
};
