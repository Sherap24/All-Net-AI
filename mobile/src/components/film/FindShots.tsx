import { useKeepAwake } from 'expo-keep-awake';
import React, { useEffect, useRef, useState } from 'react';
import { Image, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { canCall } from '../../film/balls';
import { callShots } from '../../film/callShots';
import { findShots } from '../../film/findShots';
import { type FilmMeta, tally, toCall } from '../../film/model';
import { withFound } from '../../film/scan';
import type { Film } from '../../film/store';
import { colors, display, font, space } from '../../theme';
import { PaintNumber } from '../PaintNumber';
import { Button, ProgressBar } from '../ui';
import { Hoop } from './MarkRim';

/**
 * Splits the video into shots and calls each one, on the phone. Only the ones it cannot tell go to the player, who can
 * also leave at any time and do it by hand.
 */
export function FindShots({ film, change, onDone }: { film: Film; change: (c: Partial<FilmMeta>) => Promise<boolean>; onDone: (to: 'review' | 'recap' | 'watch') => void }) {
  useKeepAwake();
  const [at, setAt] = useState({ part: 0, found: 0 });
  const [end, setEnd] = useState<'none' | 'same' | 'failed' | null>(null);
  /** Calling the shots, after finding them: how many are done. */
  const [calling, setCalling] = useState<{ done: number; of: number } | null>(null);
  const [run, setRun] = useState(0);
  const win = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const [view, setView] = useState({ w: 0, h: 0 });
  const wide = win.width > win.height;
  const big = wide ? 96 : Math.min(150, win.height * 0.17);
  const live = useRef({ film, change, onDone });
  live.current = { film, change, onDone };

  useEffect(() => {
    let stopped = false;
    setEnd(null);
    setAt({ part: 0, found: 0 });
    setCalling(null);
    const go = async () => {
      let { marks } = live.current.film;
      // Found on an earlier visit, but not called yet: no need to search again.
      if (!(canCall && live.current.film.searched && marks.some(toCall))) {
        const times = await findShots(live.current.film, (part, found) => !stopped && setAt({ part, found }), () => stopped);
        if (!times || stopped) return;
        marks = withFound(marks, times, live.current.film.removed);
        const saved = await live.current.change({ marks, searched: true });
        if (stopped) return;
        if (!saved) return setEnd('failed');
        if (!marks.some((m) => m.call === null)) return setEnd(times.length ? 'same' : 'none');
      }
      if (canCall) {
        setCalling({ done: 0, of: marks.filter(toCall).length });
        const called = await callShots(
          live.current.film,
          marks,
          async (m, done, of) => {
            const saved = await live.current.change({ marks: m });
            if (!stopped) setCalling({ done, of });
            return saved;
          },
          () => stopped,
        );
        if (stopped) return;
        if (!called) return setEnd('failed');
        marks = called;
      }
      live.current.onDone(tally(marks).waiting ? 'review' : 'recap');
    };
    go()
      .catch(() => !stopped && setEnd('failed'));
    return () => {
      stopped = true;
    };
  }, [run]);

  const title = end === 'none' ? 'No shots found' : end === 'same' ? 'No new shots' : end === 'failed' ? 'That did not work' : calling ? 'Calling your shots' : 'Finding your shots';
  const text =
    end === 'none'
      ? 'We look for a ball reaching the rim. Check that the ring sits on the rim, or watch the video and tap when a shot lands.'
      : end === 'same'
        ? 'You already called every shot we found.'
        : end === 'failed'
          ? 'This phone could not go through the video. You can still watch it and tap when a shot lands.'
          : calling
            ? 'Make or miss, one shot at a time. You settle the ones that are too close to tell. Keep the app open.'
            : canCall
              ? 'Each one is a ball reaching the rim. Next, the app calls them. Keep the app open.'
              : 'Each one is a ball reaching the rim. You decide if it went in. Keep the app open.';
  const searching = end === null;
  // The video's own picture fills the space above the words, moved so the rim is in view.
  const pic = { w: film.width ?? 9, h: film.height ?? 16 };
  const k = Math.max(view.w / pic.w, view.h / pic.h);
  const rim = film.rim;
  const slide = (room: number, content: number, at: number) => Math.min(0, Math.max(room - content, room * 0.5 - at * content));
  const left = slide(view.w, pic.w * k, rim?.x ?? 0.5);
  const top = slide(view.h, pic.h * k, rim?.y ?? 0.5);
  const panel = (
    <View style={[styles.panel, wide && { width: win.width * 0.5, justifyContent: 'center', paddingTop: insets.top + space.md }, { paddingBottom: insets.bottom + space.lg }]}>
      <Text style={styles.title} maxFontSizeMultiplier={1.3} accessibilityRole="header">{title}</Text>
      {searching ? (
        <>
          <View style={styles.count} accessible accessibilityLiveRegion="polite" accessibilityLabel={calling ? `${calling.done} of ${calling.of} called` : `${at.found} ${at.found === 1 ? 'shot' : 'shots'} so far`} testID="find-count">
            <PaintNumber style={{ color: colors.accent, fontSize: big, lineHeight: big * 1.2, marginVertical: -big * 0.16, marginLeft: -big * 0.035 }}>{String(calling ? calling.done : at.found)}</PaintNumber>
            <Text style={[styles.soFar, { marginBottom: big * 0.05 }]} allowFontScaling={false}>{calling ? `of ${calling.of} called` : 'so far'}</Text>
          </View>
          <ProgressBar value={calling ? calling.done / Math.max(1, calling.of) : at.part} testID="find-progress" />
        </>
      ) : null}
      <Text style={[font.body, { color: colors.textMuted, lineHeight: 22, marginVertical: space.lg }]}>{text}</Text>
      {end === 'failed' ? <Button testID="find-retry" title="Try again" onPress={() => setRun((n) => n + 1)} style={{ marginBottom: space.sm }} /> : null}
      <Button testID="find-skip" title={calling && searching ? 'Call the rest myself' : searching ? 'Watch the whole video instead' : 'Watch the whole video'} variant={end === 'none' || end === 'same' ? 'primary' : 'secondary'} onPress={() => onDone(calling && searching ? 'review' : 'watch')} />
    </View>
  );
  return (
    <View testID="screen-film-find" style={{ flex: 1, backgroundColor: colors.film, flexDirection: wide ? 'row' : 'column' }}>
      <View style={{ flex: 1, overflow: 'hidden' }} onLayout={(e) => setView({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })}>
        {film.thumb && view.w > 0 ? <Image source={{ uri: film.thumb }} style={{ position: 'absolute', left, top, width: pic.w * k, height: pic.h * k }} accessible={false} /> : null}
        {film.thumb && rim && view.w > 0 ? [9, 4].map((line) => <Hoop key={line} x={left + rim.x * pic.w * k} y={top + rim.y * pic.h * k} d={rim.r * 2 * pic.w * k} line={line} color={line === 9 ? colors.onSky : colors.accent} />) : null}
      </View>
      {panel}
    </View>
  );
}

const styles = StyleSheet.create({
  panel: { width: '100%', maxWidth: 560, alignSelf: 'center', paddingHorizontal: 20, paddingTop: space.xl, backgroundColor: colors.bg },
  title: { fontFamily: display.heavy, fontSize: 38, lineHeight: 42, color: colors.text, textTransform: 'uppercase' },
  count: { flexDirection: 'row', alignItems: 'flex-end', gap: 12, marginTop: space.md, marginBottom: space.sm },
  soFar: { fontFamily: display.heavy, fontSize: 30, lineHeight: 36, color: colors.text, textTransform: 'uppercase', includeFontPadding: false },
});
