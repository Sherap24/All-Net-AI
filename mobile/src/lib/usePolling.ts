import { useFocusEffect } from 'expo-router';
import { useCallback, useRef } from 'react';
import { AppState } from 'react-native';
import { nextDelay } from '../components/capture/backoff';

/**
 * Runs `tick` immediately and then every `ms` while the screen is focused.
 * `tick` returns true to stop polling. If it throws, polling slows down (up to 30 s between tries)
 * and `onRetry` is told how long until the next one. Coming back to the app polls at once.
 *
 * `isActive()` is false once the screen has lost focus: check it after awaiting, before navigating.
 * Returns a function that polls right now.
 */
export function usePolling(
  tick: (isActive: () => boolean) => Promise<boolean>,
  ms: number,
  onRetry?: (error: unknown, delayMs: number) => void,
): () => void {
  const tickRef = useRef(tick);
  tickRef.current = tick;
  const retryRef = useRef(onRetry);
  retryRef.current = onRetry;
  const nowRef = useRef<() => void>(() => {});
  useFocusEffect(
    useCallback(() => {
      let stopped = false;
      let running = false;
      let failures = 0;
      let timer: ReturnType<typeof setTimeout> | null = null;
      const isActive = () => !stopped;
      const run = async () => {
        if (running || stopped) return;
        running = true;
        if (timer) clearTimeout(timer);
        timer = null;
        let done = false;
        let delay = ms;
        try {
          done = await tickRef.current(isActive);
          failures = 0;
        } catch (e) {
          delay = nextDelay(ms, failures++);
          if (!stopped) retryRef.current?.(e, delay);
        }
        running = false;
        if (stopped) return;
        if (done) stopped = true;
        else timer = setTimeout(run, delay);
      };
      nowRef.current = () => void run();
      void run();
      const sub = AppState.addEventListener('change', (s) => {
        if (s === 'active') void run();
      });
      return () => {
        stopped = true;
        nowRef.current = () => {};
        if (timer) clearTimeout(timer);
        sub.remove();
      };
    }, [ms]),
  );
  return useCallback(() => nowRef.current(), []);
}
