import { Ionicons } from '@expo/vector-icons';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { PanResponder, Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { clampRim, type FilmMeta, type Rim, type Size } from '../../film/model';
import type { Film } from '../../film/store';
import { colors, display, font, space } from '../../theme';
import { Button, ErrorBanner, type IconName } from '../ui';
import { FilmStage } from './FilmStage';
import { Pill } from './parts';
import { Timeline } from './Timeline';
import { useFilmPlayer } from './useFilm';

/** One question: where is the rim? The answer is what the close-up follows for the whole video. */
export function MarkRim({ film, change, error, onDone }: { film: Film; change: (c: Partial<FilmMeta>) => Promise<boolean>; error: string | null; onDone: (saved: boolean) => void }) {
  const { player, status, measured } = useFilmPlayer(film, change);
  const insets = useSafeAreaInsets();
  const win = useWindowDimensions();
  const wide = win.width > win.height;
  const [rim, setRim] = useState<Rim | null>(film.rim);
  /** Where the picture is held close, so it stays still while the ring is moved on it. */
  const [near, setNear] = useState<Rim | null>(null);
  const picture = { w: film.width ?? 16, h: film.height ?? 9 };
  const saving = useRef(false);
  const save = async () => {
    if (!rim || saving.current) return;
    saving.current = true;
    if (await change({ rim, rimAt: player.currentTime, searched: false })) onDone(true);
    else saving.current = false;
  };
  // If the camera moved, the ring only fits where it was placed.
  useEffect(() => {
    if (measured && film.rim && film.rimAt > 0) player.currentTime = film.rimAt;
  }, [measured]);
  const size = (k: number) => setRim((r) => (r ? clampRim({ ...r, r: r.r * k }) : r));

  return (
    <View style={{ flex: 1, flexDirection: wide ? 'row' : 'column', paddingLeft: insets.left, paddingRight: insets.right, paddingTop: insets.top, backgroundColor: colors.film }} testID="screen-film-rim">
      <View style={{ flex: 1 }}>
        <FilmStage player={player} status={status} picture={picture} rim={near}>
          {/* Not before the picture has its real shape: a place on it would end up somewhere else. */}
          {(at) => (measured ? <Ring at={at} rim={rim} onChange={setRim} onEnd={(r) => setNear((n) => n ?? r)} /> : null)}
        </FilmStage>
        {near ? (
          <View style={{ position: 'absolute', right: 12, bottom: 10 }}>
            <Pill testID="rim-full" icon="contract" label="Full court" on onPress={() => setNear(null)} />
          </View>
        ) : rim ? (
          <View style={{ position: 'absolute', right: 12, bottom: 10 }}>
            <Pill testID="rim-near" icon="expand" label="Rim" onPress={() => setNear(rim)} />
          </View>
        ) : null}
      </View>
      <ScrollView style={[{ flexGrow: 0, backgroundColor: colors.bg }, wide ? { width: Math.min(360, win.width * 0.42) } : { width: '100%' }]} contentContainerStyle={{ width: '100%', maxWidth: 520, alignSelf: 'center', paddingBottom: insets.bottom + space.sm }}>
        <Timeline player={player} durationS={film.durationS ?? player.duration} />
        <View style={styles.body}>
          <Text style={styles.title} maxFontSizeMultiplier={1.2} accessibilityRole="header">Tap the rim</Text>
          <Text style={[font.body, { color: colors.textMuted, marginTop: 4, marginBottom: space.md }]}>
            {rim ? 'Match the ring to the rim. Once is enough for the whole video.' : "If you can't see it here, move along the video first."}
          </Text>
          <ErrorBanner message={error} />
          {rim ? (
            <View style={styles.row}>
              <Step testID="rim-smaller" icon="remove" label="Smaller ring" onPress={() => size(1 / 1.15)} />
              <Text style={styles.between} maxFontSizeMultiplier={1.3}>Ring size</Text>
              <Step testID="rim-bigger" icon="add" label="Bigger ring" onPress={() => size(1.15)} />
            </View>
          ) : null}
          <Pressable testID="rim-save" accessibilityRole="button" accessibilityState={{ disabled: !rim }} disabled={!rim} onPress={() => void save()} style={({ pressed }) => [styles.save, pressed && { backgroundColor: colors.text }, !rim && { opacity: 0.45 }]}>
            <Text style={styles.saveText} maxFontSizeMultiplier={1.4}>Save the rim</Text>
          </Pressable>
          <Button testID="rim-skip" title={film.rim ? 'Cancel' : 'Skip for now'} variant="ghost" onPress={() => onDone(false)} />
        </View>
      </ScrollView>
    </View>
  );
}

function Step({ testID, icon, label, onPress }: { testID: string; icon: IconName; label: string; onPress: () => void }) {
  return (
    <Pressable testID={testID} accessibilityRole="button" accessibilityLabel={label} onPress={onPress} style={({ pressed }) => [styles.step, pressed && { backgroundColor: colors.border }]}>
      <Ionicons name={icon} size={24} color={colors.text} />
    </Pressable>
  );
}

function Ring({ at, rim, onChange, onEnd }: { at: { left: number; top: number } & Size; rim: Rim | null; onChange: (r: Rim) => void; /** The finger left the picture. */ onEnd: (r: Rim) => void }) {
  const live = useRef({ at, rim, onChange, onEnd });
  live.current = { at, rim, onChange, onEnd };
  const pan = useMemo(() => {
    let start = { x: 0, y: 0 };
    // Kept here too, because a quick tap can end before the screen has caught up.
    let last: Rim | null = null;
    const put = (x: number, y: number) => {
      const { at: a, rim: r, onChange: f } = live.current;
      last = clampRim({ x: x / a.w, y: y / a.h, r: r?.r ?? 0.035 });
      f(last);
    };
    return PanResponder.create({
      onStartShouldSetPanResponder: () => true,
      onMoveShouldSetPanResponder: () => true,
      onPanResponderTerminationRequest: () => false,
      onPanResponderGrant: (e) => {
        const { at: a, rim: r } = live.current;
        const p = { x: e.nativeEvent.locationX, y: e.nativeEvent.locationY };
        // Near the ring a drag nudges it from where it is, so the finger doesn't have to cover it.
        start = r && Math.hypot(p.x - r.x * a.w, p.y - r.y * a.h) < 60 ? { x: r.x * a.w, y: r.y * a.h } : p;
        put(start.x, start.y);
      },
      onPanResponderMove: (_e, g) => put(start.x + g.dx, start.y + g.dy),
      onPanResponderRelease: () => last && live.current.onEnd(last),
    });
  }, []);
  const d = rim ? rim.r * 2 * at.w : 0;
  return (
    <View
      {...pan.panHandlers}
      testID="rim-canvas"
      accessible
      accessibilityLabel={rim ? 'The rim is marked. Tap somewhere else to move it' : 'Video. Tap the rim'}
      style={{ position: 'absolute', left: at.left, top: at.top, width: at.w, height: at.h }}
    >
      {rim ? (
        <>
          <Hoop x={rim.x * at.w} y={rim.y * at.h} d={d} line={9} color={colors.onSky} />
          <Hoop x={rim.x * at.w} y={rim.y * at.h} d={d} line={4} color={colors.accent} />
        </>
      ) : null}
    </View>
  );
}

/** A circle drawn around `d`, so its line never covers the rim itself. */
export function Hoop({ x, y, d, line, color }: { x: number; y: number; d: number; line: number; color: string }) {
  // Both rings share one middle line, so the dark one shows evenly on each side of the yellow one.
  const size = d + 9 + line;
  return <View pointerEvents="none" style={{ position: 'absolute', left: x - size / 2, top: y - size / 2, width: size, height: size, borderRadius: size / 2, borderWidth: line, borderColor: color }} />;
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: 20, paddingTop: space.md },
  title: { fontFamily: display.heavy, fontSize: 38, lineHeight: 42, color: colors.text, textTransform: 'uppercase' },
  row: { flexDirection: 'row', gap: 2, marginBottom: space.md },
  step: { flex: 1, minHeight: 52, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.surfaceAlt },
  between: { minWidth: 96, paddingHorizontal: 8, textAlign: 'center', textAlignVertical: 'center', lineHeight: 52, fontSize: 15, fontWeight: '600', color: colors.text, backgroundColor: colors.surface },
  save: { minHeight: 66, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 12, backgroundColor: colors.accent },
  saveText: { fontFamily: display.heavy, fontSize: 27, lineHeight: 31, color: colors.onAccent, textTransform: 'uppercase' },
});
