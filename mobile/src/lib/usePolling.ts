import { useFocusEffect } from 'expo-router';
import { useCallback, useRef } from 'react';

/**
 * Runs `tick` immediately and then every `ms` while the screen is focused.
 * `tick` returns true to stop polling.
 */
export function usePolling(tick: () => Promise<boolean>, ms: number) {
  const tickRef = useRef(tick);
  tickRef.current = tick;
  useFocusEffect(
    useCallback(() => {
      let stopped = false;
      let timer: ReturnType<typeof setTimeout> | null = null;
      const run = async () => {
        let done = false;
        try {
          done = await tickRef.current();
        } catch {
          done = false;
        }
        if (!stopped && !done) timer = setTimeout(run, ms);
      };
      void run();
      return () => {
        stopped = true;
        if (timer) clearTimeout(timer);
      };
    }, [ms]),
  );
}
