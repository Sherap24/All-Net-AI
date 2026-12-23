import type { CorrectionLabel } from '../api/types';

// Pure helpers for the sample workout's saved calls, kept free of React Native so they can be tested in Node.

export type SampleCalls = Record<number, CorrectionLabel>;

const LABELS: CorrectionLabel[] = ['made', 'missed', 'not_a_shot', 'cant_tell'];

/** Reads saved calls. Anything damaged or unknown is dropped instead of crashing the app. */
export function parseCalls(raw: string | null, knownIds: number[]): SampleCalls {
  if (!raw) return {};
  let data: unknown;
  try {
    data = JSON.parse(raw);
  } catch {
    return {};
  }
  if (!data || typeof data !== 'object' || Array.isArray(data)) return {};
  const out: SampleCalls = {};
  for (const id of knownIds) {
    const v = (data as Record<string, unknown>)[String(id)];
    if (typeof v === 'string' && (LABELS as string[]).includes(v)) out[id] = v as CorrectionLabel;
  }
  return out;
}

/** Sets one call, or removes it when `label` is null. Repeating the same call changes nothing. */
export function withCall(calls: SampleCalls, id: number, label: CorrectionLabel | null): SampleCalls {
  const next = { ...calls };
  if (label == null) delete next[id];
  else next[id] = label;
  return next;
}
