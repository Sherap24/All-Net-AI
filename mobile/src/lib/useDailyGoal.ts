import { useCallback, useState } from 'react';
import { DEFAULT_GOAL, loadDailyGoal, saveDailyGoal, type DailyGoal } from './prefs';
import { useOnFocus } from './useOnFocus';

/** The player's daily shot goal, re-read whenever the screen comes back into focus. */
export function useDailyGoal(): [DailyGoal, (g: DailyGoal) => Promise<void>] {
  const [goal, setGoal] = useState<DailyGoal>(DEFAULT_GOAL);
  useOnFocus(
    useCallback(async () => {
      setGoal(await loadDailyGoal());
    }, []),
  );
  const update = useCallback(async (g: DailyGoal) => {
    setGoal(g);
    await saveDailyGoal(g);
  }, []);
  return [goal, update];
}
