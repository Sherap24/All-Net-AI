import type { VideoPlayer } from 'expo-video';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { PanResponder, StyleSheet, Text, View } from 'react-native';
import { clock, type Mark } from '../../film/model';
import { colors, text } from '../../theme';

const PAD = 20;

/** Where the video is, and where the marked shots are. Drag or tap to move through it. */
export function Timeline({ player, durationS, marks = [], onSeek }: { player: VideoPlayer; durationS: number; marks?: Mark[]; onSeek?: () => void }) {
  const [t, setT] = useState(player.currentTime);
  const [width, setWidth] = useState(0);
  const dragging = useRef(false);
  const live = useRef({ width, durationS, onSeek });
  live.current = { width, durationS, onSeek };

  useEffect(() => {
    const sub = player.addListener('timeUpdate', (e) => {
      if (!dragging.current) setT(e.currentTime);
    });
    return () => sub.remove();
  }, [player]);

  const pan = useMemo(() => {
    let resume = false;
    let from = 0;
    let last = 0;
    const to = (x: number, final: boolean) => {
      const { width: w, durationS: d } = live.current;
      if (!(w > 0 && d > 0)) return;
      const at = Math.max(0, Math.min(1, (x - PAD) / (w - 2 * PAD))) * d;
      setT(at);
      // Seeking on every touch event would queue up faster than the phone can show.
      const now = Date.now();
      if (final || now - last > 70) {
        last = now;
        player.currentTime = at;
      }
    };
    const end = (x: number) => {
      to(x, true);
      dragging.current = false;
      player.scrubbingModeOptions = { scrubbingModeEnabled: false };
      if (resume) player.play();
    };
    return PanResponder.create({
      onStartShouldSetPanResponder: () => true,
      onMoveShouldSetPanResponder: () => true,
      onPanResponderTerminationRequest: () => false,
      onPanResponderGrant: (e) => {
        dragging.current = true;
        resume = player.playing;
        player.pause();
        player.scrubbingModeOptions = { scrubbingModeEnabled: true };
        live.current.onSeek?.();
        from = e.nativeEvent.locationX;
        to(from, false);
      },
      onPanResponderMove: (_e, g) => to(from + g.dx, false),
      onPanResponderRelease: (_e, g) => end(from + g.dx),
      onPanResponderTerminate: (_e, g) => end(from + g.dx),
    });
  }, [player]);

  const nudge = (s: number) => {
    onSeek?.();
    const at = Math.max(0, Math.min(durationS, player.currentTime + s));
    player.currentTime = at;
    setT(at);
  };
  const frac = (s: number) => (durationS > 0 ? Math.max(0, Math.min(1, s / durationS)) : 0);
  const line = Math.max(0, width - 2 * PAD);

  return (
    <View>
      <View
        {...pan.panHandlers}
        testID="film-timeline"
        accessible
        accessibilityRole="adjustable"
        accessibilityLabel="Position in the video"
        accessibilityValue={{ text: `${clock(t)} of ${clock(durationS)}` }}
        accessibilityActions={[{ name: 'increment' }, { name: 'decrement' }]}
        onAccessibilityAction={(e) => nudge(e.nativeEvent.actionName === 'increment' ? 5 : -5)}
        onLayout={(e) => setWidth(e.nativeEvent.layout.width)}
        style={styles.touch}
      >
        <View style={styles.track} pointerEvents="none">
          <View style={[styles.done, { width: line * frac(t) }]} />
        </View>
        {/* Makes stand up from the line and misses hang below it, so colour is not the only cue. Shots without a call sit on the line. */}
        {marks.map((m) => (
          <View
            key={m.id}
            pointerEvents="none"
            style={[styles.tick, { left: PAD + line * frac(m.t) - 2, backgroundColor: m.call === 'made' ? colors.made : m.call === 'missed' ? colors.missed : colors.uncertain }, m.call === 'made' ? { top: 7 } : m.call === 'missed' ? { bottom: 7 } : { top: 16 }]}
          />
        ))}
        <View pointerEvents="none" style={[styles.head, { left: PAD + line * frac(t) - 10 }]} />
      </View>
      <View style={styles.times} pointerEvents="none">
        <Text style={styles.time} maxFontSizeMultiplier={1.3} testID="film-time">{clock(t)}</Text>
        <Text style={styles.time} maxFontSizeMultiplier={1.3}>{clock(durationS)}</Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  touch: { height: 48, justifyContent: 'center' },
  track: { marginHorizontal: PAD, height: 4, backgroundColor: colors.border },
  done: { height: 4, backgroundColor: colors.text },
  tick: { position: 'absolute', width: 4, height: 15 },
  /** Ringed in the background, so it stands clear of the marks. */
  head: { position: 'absolute', width: 20, height: 20, borderRadius: 10, backgroundColor: colors.text, borderWidth: 2, borderColor: colors.bg },
  times: { flexDirection: 'row', justifyContent: 'space-between', paddingHorizontal: PAD, marginTop: -8 },
  time: { fontSize: 13, fontFamily: text.semibold, color: colors.textMuted, fontVariant: ['tabular-nums'] },
});
