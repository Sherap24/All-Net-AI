import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef } from 'react';

/**
 * Runs `fn` on mount and whenever the screen regains focus. Concurrent calls are
 * collapsed. (Mount is handled separately because a screen re-mounted by an auth
 * swap does not always receive a focus event on web.)
 */
export function useOnFocus(fn: () => Promise<void>) {
  const ref = useRef(fn);
  ref.current = fn;
  const inflight = useRef(false);
  const run = useCallback(() => {
    if (inflight.current) return;
    inflight.current = true;
    ref.current().finally(() => {
      inflight.current = false;
    });
  }, []);
  useEffect(() => {
    run();
  }, [run]);
  useFocusEffect(run);
}
