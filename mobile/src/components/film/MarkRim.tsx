import React, { useMemo, useRef, useState } from 'react';
import { PanResponder, ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { clampRim, type FilmMeta, type Rim, type Size } from '../../film/model';
import type { Film } from '../../film/store';
import { colors, font, space } from '../../theme';
import { Button, ErrorBanner } from '../ui';
import { FilmStage } from './FilmStage';
import { Timeline } from './Timeline';
import { useFilmPlayer } from './useFilm';

/** One question: where is the rim? The answer is what the close-up follows for the whole video. */
export function MarkRim({ film, change, error, onDone }: { film: Film; change: (c: Partial<FilmMeta>) => Promise<boolean>; error: string | null; onDone: (saved: boolean) => void }) {
  const { player, status } = useFilmPlayer(film, change);
  const insets = useSafeAreaInsets();
  const win = useWindowDimensions();
  const wide = win.width > win.height;
  const [rim, setRim] = useState<Rim | null>(film.rim);
  const picture = { w: film.width ?? 16, h: film.height ?? 9 };
  const save = async () => {
    if (rim && (await change({ rim, searched: false }))) onDone(true);
  };
  const size = (k: number) => setRim((r) => (r ? clampRim({ ...r, r: r.r * k }) : r));

  return (
    <View style={{ flex: 1, backgroundColor: colors.bg, flexDirection: wide ? 'row' : 'column', paddingLeft: insets.left, paddingRight: insets.right, paddingTop: insets.top }} testID="screen-film-rim">
      <FilmStage player={player} status={status} picture={picture} rim={null}>
        {(at) => <Ring at={at} rim={rim} onChange={setRim} />}
      </FilmStage>
      <ScrollView style={wide ? { flexGrow: 0, width: Math.min(360, win.width * 0.42) } : styles.panel} contentContainerStyle={{ paddingBottom: insets.bottom + space.md }}>
        <Timeline player={player} durationS={film.durationS ?? player.duration} />
        <View style={styles.body}>
          <Text style={font.h2} accessibilityRole="header">Tap the rim</Text>
          <Text style={[font.body, { color: colors.textMuted, marginTop: 2, marginBottom: space.md }]}>
            {rim ? 'Drag to line it up. Make the ring as wide as the rim.' : "If you can't see it here, move along the video first."}
          </Text>
          <ErrorBanner message={error} />
          {rim ? (
            <View style={styles.row}>
              <Button testID="rim-smaller" title="Smaller" icon="remove" variant="secondary" small onPress={() => size(1 / 1.15)} style={{ flex: 1 }} />
              <Button testID="rim-bigger" title="Bigger" icon="add" variant="secondary" small onPress={() => size(1.15)} style={{ flex: 1 }} />
            </View>
          ) : null}
          <Button testID="rim-save" title="Save the rim" disabled={!rim} onPress={() => void save()} />
          <Button testID="rim-skip" title={film.rim ? 'Cancel' : 'Skip for now'} variant="ghost" onPress={() => onDone(false)} />
        </View>
      </ScrollView>
    </View>
  );
}

function Ring({ at, rim, onChange }: { at: { left: number; top: number } & Size; rim: Rim | null; onChange: (r: Rim) => void }) {
  const live = useRef({ at, rim, onChange });
  live.current = { at, rim, onChange };
  const pan = useMemo(() => {
    let start = { x: 0, y: 0 };
    const put = (x: number, y: number) => {
      const { at: a, rim: r, onChange: f } = live.current;
      f(clampRim({ x: x / a.w, y: y / a.h, r: r?.r ?? 0.035 }));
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
        <View pointerEvents="none" style={[styles.ring, { left: rim.x * at.w - d / 2 - 3, top: rim.y * at.h - d / 2 - 3, width: d + 6, height: d + 6, borderRadius: d / 2 + 3 }]} />
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  panel: { flexGrow: 0, width: '100%', maxWidth: 520, alignSelf: 'center' },
  body: { paddingHorizontal: 20, paddingTop: space.md },
  row: { flexDirection: 'row', gap: space.sm, marginBottom: space.sm },
  ring: { position: 'absolute', borderWidth: 3, borderColor: colors.accent },
});
