import { useEffect, useRef, useState } from 'react';
import { AccessibilityInfo, Animated, Easing } from 'react-native';

/**
 * Motion is small and rare here: a count-up, ring ticks and a row stagger when a number changes. Core Animated
 * is enough for that (opacity and translate run on the native driver), so the app carries no extra native module.
 * Every animation shows its end state at once under reduced motion.
 */
export const EASE_OUT = Easing.bezier(0.23, 1, 0.32, 1);

/** null until known, so the first frame can already be the end state. */
export function useReducedMotion(): boolean | null {
  const [reduced, setReduced] = useState<boolean | null>(null);
  useEffect(() => {
    let live = true;
    AccessibilityInfo.isReduceMotionEnabled()
      .catch(() => false)
      .then((r) => live && setReduced(!!r));
    const sub = AccessibilityInfo.addEventListener?.('reduceMotionChanged', (r: boolean) => setReduced(r));
    return () => {
      live = false;
      sub?.remove?.();
    };
  }, []);
  return reduced;
}

/**
 * A number that counts from where it was to `to`. Starts at `from` the first time. Whole numbers only.
 * `onStep` runs for every whole number passed, for a haptic tick.
 */
export function useCountUp(to: number, { from = 0, duration = 700, delay = 0, onStep }: { from?: number; duration?: number; delay?: number; onStep?: (n: number) => void } = {}): number {
  const reduced = useReducedMotion();
  const [shown, setShown] = useState(from);
  const value = useRef(new Animated.Value(from)).current;
  const last = useRef(from);
  const step = useRef(onStep);
  step.current = onStep;
  useEffect(() => {
    if (reduced === null) return;
    if (reduced || to === last.current) {
      value.setValue(to);
      last.current = to;
      setShown(to);
      return;
    }
    const id = value.addListener(({ value: v }) => {
      const n = Math.round(v);
      if (n !== last.current) {
        last.current = n;
        setShown(n);
        step.current?.(n);
      }
    });
    const anim = Animated.timing(value, { toValue: to, duration: Math.min(duration, 120 + Math.abs(to - last.current) * 18), delay, easing: EASE_OUT, useNativeDriver: false });
    anim.start(() => {
      last.current = to;
      setShown(to);
    });
    return () => {
      anim.stop();
      value.removeListener(id);
    };
  }, [to, reduced, value, duration, delay]);
  return reduced ? to : shown;
}

/** Fades and lifts children in, `index` steps after the first. Under reduced motion they are simply there. */
export function useEnter(index: number, { step = 60, delay = 0, run = true }: { step?: number; delay?: number; run?: boolean } = {}) {
  const reduced = useReducedMotion();
  const t = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    if (reduced === null || !run) return;
    if (reduced) {
      t.setValue(1);
      return;
    }
    const anim = Animated.timing(t, { toValue: 1, duration: 240, delay: delay + index * step, easing: EASE_OUT, useNativeDriver: true });
    anim.start();
    return () => anim.stop();
  }, [reduced, run, t, index, step, delay]);
  if (reduced) return {};
  return { opacity: t, transform: [{ translateY: t.interpolate({ inputRange: [0, 1], outputRange: [6, 0] }) }] };
}
