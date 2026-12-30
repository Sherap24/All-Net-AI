import { Ionicons } from '@expo/vector-icons';
import { router } from 'expo-router';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ActivityIndicator, Image, Linking, Platform, Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import type { PickedVideo } from '../../api/types';
import { canCall } from '../../film/balls';
import { kindLabel, type Mark, tally, tallyLine, toCall } from '../../film/model';
import { progress } from '../../film/progress';
import { type Film, films } from '../../film/store';
import { fmtBytes, fmtDate, fmtDateTime, fmtDuration } from '../../lib/format';
import { CaptureError, pickFromLibrary, recoverPendingVideo, takeRecoveredVideo } from '../../lib/pickVideo';
import { useOnFocus } from '../../lib/useOnFocus';
import { colors, display, font, space, text, tnum } from '../../theme';
import { ShotStrip } from '../score/ShotMarks';
import { SetupTips } from '../SetupTips';
import { Button, ErrorBanner, type IconName, Loading } from '../ui';

const size = (f: Film) => (f.freed ? 'video deleted' : fmtBytes(f.bytes));
const day = (iso: string) => (new Date(iso).toDateString() === new Date().toDateString() ? 'Today' : fmtDate(iso));
const tape = (marks: Mark[]) => marks.map((m) => m.call ?? ('open' as const));

/** Straight to what is next for a video: calling its shots, its recap, or marking shots by hand. */
function open(f: Film) {
  if (f.freed) return router.navigate(`/film/${f.id}/recap`);
  const { called, waiting } = tally(f.marks);
  // Found before the app could call shots, or left halfway.
  if (canCall && f.rim && f.marks.some(toCall)) return router.navigate(`/film/${f.id}/find`);
  router.navigate(waiting ? `/film/${f.id}?close=1&review=1` : called ? `/film/${f.id}/recap` : `/film/${f.id}`);
}

/** Film yourself or bring in a video, and the videos already on this phone. Needs no account and no server. */
export function FilmHome({ onClose }: { /** Leave out where there is nothing to go back to, such as a tab. */ onClose?: () => void }) {
  const win = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const [list, setList] = useState<Film[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [settings, setSettings] = useState(false);
  const [adding, setAdding] = useState(false);
  const busy = useRef(false);

  useOnFocus(
    useCallback(async () => {
      try {
        setList(await films.list());
      } catch {
        setList([]);
        setError('Your videos could not be opened. Close the app and try again.');
      }
    }, []),
  );

  const add = useCallback(async (v: PickedVideo) => {
    const id = await films.add(v).catch(() => {
      throw new Error('That video could not be saved. Check that this phone has enough free space.');
    });
    router.navigate(`/film/${id}/rim`);
  }, []);

  const pick = async () => {
    if (busy.current) return;
    busy.current = true;
    setError(null);
    setSettings(false);
    setAdding(true);
    try {
      const v = await pickFromLibrary();
      if (v) await add(v);
    } catch (e) {
      setError((e as Error).message);
      setSettings(e instanceof CaptureError && e.openSettings);
    } finally {
      busy.current = false;
      setAdding(false);
    }
  };

  // Android may close the app while the gallery is open. The chosen video is still waiting.
  useEffect(() => {
    void recoverPendingVideo().then(async (found) => {
      const v = found && !busy.current ? takeRecoveredVideo() : null;
      if (v) await add(v).catch((e) => setError((e as Error).message));
    });
  }, [add]);

  const total = useMemo(() => (list ? progress(list) : null), [list]);
  const web = Platform.OS === 'web';
  const width = Math.min(win.width - insets.left - insets.right, 520);

  return (
    <ScrollView
      testID="screen-films"
      style={{ flex: 1, backgroundColor: colors.bg }}
      contentContainerStyle={{ alignItems: 'center', paddingBottom: insets.bottom + space.xl }}
    >
      <View style={[styles.head, { width, paddingTop: insets.top + 8 }]}>
        {onClose ? (
          <Pressable testID="films-close" accessibilityRole="button" accessibilityLabel="Go back" onPress={onClose} style={styles.back}>
            <Ionicons name="chevron-back" size={24} color={colors.text} />
          </Pressable>
        ) : null}
        <Text style={font.title} accessibilityRole="header">Your shots</Text>
      </View>

      <View style={[styles.body, { width }]} testID="film-home">
        <ErrorBanner message={error} testID="film-home-error" />
        {settings ? <Button testID="film-settings" title="Open settings" variant="secondary" onPress={() => void Linking.openSettings()} style={{ marginBottom: space.md }} /> : null}
        <View style={{ gap: 10 }}>
          {web ? null : <Action testID="film-record" title="Film a session" icon="videocam-outline" main disabled={adding} onPress={() => router.navigate('/film/record')} />}
          <Action testID="film-pick" title={adding ? 'Getting your video' : 'Choose a video'} main={web} busy={adding} onPress={() => void pick()} />
        </View>
        <Text style={[font.small, { marginTop: space.md, lineHeight: 19 }]}>
          {web ? 'Videos stay in this browser until you close the page.' : 'Videos stay on this phone.'} For the smoothest slow motion, use your camera app's slow-motion mode and choose that video here.
        </Text>

        {list === null ? <Loading /> : null}
        {list?.length === 0 ? (
          <View style={{ marginTop: space.xl }}>
            <SetupTips testID="film-tips" title="Before you film" />
          </View>
        ) : null}
        {total?.called ? <Total made={total.made} called={total.called} /> : null}
        {list?.map((f, i) => (i === 0 ? <Latest key={f.id} f={f} width={width - 40} height={148 * (width / 390)} /> : <Row key={f.id} f={f} index={i} />))}
        {list ? (
          <View style={styles.send}>
            <Button testID="film-feedback" title="Send feedback" variant="secondary" onPress={() => router.navigate('/film/feedback')} />
            {web || !list.length ? null : (
              <Text testID="film-only-here" style={[font.small, { marginTop: space.md, lineHeight: 19 }]}>
                Your videos and results are only on this phone. Removing the app or losing the phone loses them.
              </Text>
            )}
          </View>
        ) : null}
      </View>
    </ScrollView>
  );
}

function Action({ testID, title, icon, main, busy, disabled, onPress }: { testID: string; title: string; icon?: IconName; main?: boolean; busy?: boolean; disabled?: boolean; onPress: () => void }) {
  const fg = main ? colors.onAccent : colors.text;
  return (
    <Pressable
      testID={testID}
      accessibilityRole="button"
      accessibilityLabel={title}
      accessibilityState={{ busy: !!busy, disabled: !!(busy || disabled) }}
      disabled={busy || disabled}
      onPress={onPress}
      style={({ pressed }) => [styles.action, main ? styles.main : styles.second, pressed && { transform: [{ scale: 0.97 }] }]}
    >
      {busy ? <ActivityIndicator color={fg} /> : icon ? <Ionicons name={icon} size={20} color={fg} /> : null}
      <Text style={main ? styles.mainText : styles.secondText} maxFontSizeMultiplier={1.4}>{title}</Text>
    </Pressable>
  );
}

/** Every session together, and the way to how it changed over time. */
function Total({ made, called }: { made: number; called: number }) {
  return (
    <Pressable
      testID="film-progress"
      accessibilityRole="button"
      accessibilityLabel={`Your progress. ${made} of ${called} in all`}
      onPress={() => router.navigate('/film/progress')}
      style={({ pressed }) => [styles.total, pressed && { backgroundColor: colors.surface }]}
    >
      <View style={{ flex: 1 }}>
        <Text style={styles.day}>Your progress</Text>
        <Text style={font.small}>{made} of {called} in all</Text>
      </View>
      <Text style={styles.tally} maxFontSizeMultiplier={1.2}>{Math.round((100 * made) / called)}%</Text>
      <Ionicons name="chevron-forward" size={20} color={colors.textMuted} />
    </Pressable>
  );
}

/** The newest video, big: how it went, or what is still to do. */
function Latest({ f, width, height }: { f: Film; width: number; height: number }) {
  const { made, called, waiting } = tally(f.marks);
  // Slid so the rim, or the upper part of the picture, shows above the words.
  const picH = (width * (f.height ?? 9)) / (f.width ?? 16);
  const top = Math.min(0, Math.max(height - picH, height * 0.3 - (f.rim?.y ?? 0.3) * picH));
  return (
    <Pressable testID="film-row-0" accessibilityRole="button" accessibilityLabel={`Video from ${fmtDateTime(f.createdAt)}. ${tallyLine(f.marks)}`} onPress={() => open(f)} style={({ pressed }) => [{ marginTop: space.xl, marginBottom: space.md }, pressed && { opacity: 0.8 }]}>
      <View style={{ height, overflow: 'hidden', backgroundColor: colors.film, justifyContent: 'flex-end', borderRadius: 16 }}>
        {f.thumb ? <Image source={{ uri: f.thumb }} style={{ position: 'absolute', left: 0, top, width, height: Math.max(picH, height) }} resizeMode="cover" /> : null}
        <View style={styles.caption}>
          {called ? (
            <View style={{ flexDirection: 'row', alignItems: 'flex-end' }}>
              <Text style={[font.d2, { fontSize: 56, lineHeight: 56 }]} allowFontScaling={false}>{made}</Text>
              <Text style={styles.of} allowFontScaling={false}>of {called}</Text>
            </View>
          ) : (
            <Text style={[styles.of, { marginLeft: 0 }]} maxFontSizeMultiplier={1.3}>{waiting ? `${waiting} to call` : 'No shots yet'}</Text>
          )}
          <Text style={styles.when} maxFontSizeMultiplier={1.3}>{day(f.createdAt)}, {fmtDuration(f.durationS)}{'\n'}{f.kind ? `${kindLabel(f.kind)}, ` : ''}{size(f)}</Text>
        </View>
      </View>
      {f.marks.length ? (
        <View style={{ marginTop: 10 }}>
          <ShotStrip marks={tape(f.marks)} size={11} gap={4} />
        </View>
      ) : null}
      {called && waiting ? <Text style={[font.small, { color: colors.text, marginTop: 6 }]}>{waiting} still to call</Text> : null}
    </Pressable>
  );
}

function Row({ f, index }: { f: Film; index: number }) {
  const { made, called, waiting } = tally(f.marks);
  return (
    <Pressable
      testID={`film-row-${index}`}
      accessibilityRole="button"
      accessibilityLabel={`Video from ${fmtDateTime(f.createdAt)}. ${tallyLine(f.marks)}`}
      onPress={() => open(f)}
      style={({ pressed }) => [styles.row, pressed && { backgroundColor: colors.surface }]}
    >
      <View style={{ width: 104 }}>
        <Text style={styles.day}>{day(f.createdAt)}</Text>
        <Text style={font.small}>{fmtDuration(f.durationS)}, {size(f)}</Text>
        {f.kind ? <Text style={font.small}>{kindLabel(f.kind)}</Text> : null}
      </View>
      <View style={{ flex: 1 }}>{f.marks.length ? <ShotStrip marks={tape(f.marks)} size={8} gap={3} /> : null}</View>
      <Text style={called ? styles.tally : font.small} maxFontSizeMultiplier={1.2}>{called ? `${made}/${called}` : waiting ? `${waiting} to call` : 'No shots yet'}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  head: { flexDirection: 'row', alignItems: 'center', gap: 4, paddingHorizontal: 20, minHeight: 72 },
  back: { width: 48, height: 48, marginLeft: -14, justifyContent: 'center', alignItems: 'center' },
  body: { paddingHorizontal: 20, paddingTop: 6 },
  action: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 10, paddingHorizontal: 12, paddingVertical: 8, borderRadius: 14 },
  main: { minHeight: 56, backgroundColor: colors.accent },
  mainText: { fontFamily: text.semibold, fontSize: 17, color: colors.onAccent },
  second: { minHeight: 56, backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border },
  secondText: { fontFamily: text.semibold, fontSize: 17, color: colors.text },
  /** Plain ground behind the words, because the picture can be anything. */
  caption: { flexDirection: 'row', alignItems: 'flex-end', justifyContent: 'space-between', paddingHorizontal: 12, paddingVertical: 8, backgroundColor: 'rgba(11,13,16,0.78)' },
  of: { fontFamily: text.semibold, fontSize: 18, lineHeight: 24, color: colors.text, marginLeft: 8, marginBottom: 4 },
  when: { fontFamily: text.medium, fontSize: 13, lineHeight: 18, color: colors.text, textAlign: 'right' },
  send: { marginTop: space.lg, paddingTop: space.lg, borderTopWidth: 1, borderColor: colors.border },
  total: { flexDirection: 'row', alignItems: 'center', gap: space.sm, minHeight: 68, marginTop: space.lg, borderTopWidth: 1, borderBottomWidth: 1, borderColor: colors.border },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.lg, minHeight: 68, borderTopWidth: 1, borderColor: colors.border },
  day: { fontFamily: text.semibold, fontSize: 15, color: colors.text },
  tally: { fontFamily: display.num, fontSize: 26, lineHeight: 30, minWidth: 64, textAlign: 'right', color: colors.text, ...tnum },
});
