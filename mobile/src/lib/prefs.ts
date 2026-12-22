import { Platform } from 'react-native';
import * as SecureStore from 'expo-secure-store';

/** Daily shot goals a player can pick. Anything else read from storage is ignored. */
export const GOAL_OPTIONS = [30, 50, 100] as const;
export type DailyGoal = (typeof GOAL_OPTIONS)[number];
export const DEFAULT_GOAL: DailyGoal = 50;

const KEY = 'allnet_daily_goal';

function parseGoal(raw: string | null | undefined): DailyGoal {
  const n = Number(raw);
  return (GOAL_OPTIONS as readonly number[]).includes(n) ? (n as DailyGoal) : DEFAULT_GOAL;
}

/** The goal is a device setting, not account data, so it lives next to the auth token storage. */
export async function loadDailyGoal(): Promise<DailyGoal> {
  try {
    if (Platform.OS === 'web') return parseGoal(window.localStorage.getItem(KEY));
    return parseGoal(await SecureStore.getItemAsync(KEY));
  } catch {
    return DEFAULT_GOAL;
  }
}

export async function saveDailyGoal(goal: DailyGoal): Promise<void> {
  if (!(GOAL_OPTIONS as readonly number[]).includes(goal)) return;
  try {
    if (Platform.OS === 'web') window.localStorage.setItem(KEY, String(goal));
    else await SecureStore.setItemAsync(KEY, String(goal));
  } catch {
    // Storage unavailable (private mode): the goal just resets to the default next time.
  }
}
