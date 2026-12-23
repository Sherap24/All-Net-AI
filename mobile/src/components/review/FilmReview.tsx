import { Ionicons } from '@expo/vector-icons';
import * as Haptics from 'expo-haptics';
import { useNavigation } from 'expo-router';
import type { VideoSource } from 'expo-video';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { AccessibilityInfo, Image, ImageSourcePropType, Platform, Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import Svg, { Defs, LinearGradient, Rect, Stop } from 'react-native-svg';
import type { CorrectionLabel, SessionDetail, Shot } from '../../api/types';
import { fmtPct } from '../../lib/format';
import { finalOutcome, isPending, sessionStats } from '../../lib/stats';
import { colors, display, font, space } from '../../theme';
import { Button, ErrorBanner, Loading, Screen } from '../ui';
import { CallPad } from './CallPad';
import { ContactStrip } from './ContactStrip';
import { FilmPlayer } from './FilmPlayer';
import { nextIndex } from './queue';

/** Where shots come from and where calls are saved: the server, or the sample on this phone. */
export interface ReviewSource {
  load: () => Promise<SessionDetail>;
  /** Saves a call; null puts the shot back to having no call. Must reject if it was not saved. */
  save: (shotId: number, label: CorrectionLabel | null) => Promise<void>;
  media: (shot: Shot) => { clip: VideoSource; thumb: ImageSourcePropType | null };
  /** Known rim position, for the close-up button. */
  rim?: { x: number; y: number };
  portrait: boolean;
  /** Short label shown on the film, such as "Simulated". */
  tag?: string;
  why?: (shot: Shot) => string | null;
}

/** After a call, ignore taps this long, so a double tap does not also call the next shot unseen. */
const REST_MS = 350;

type Call = { shotId: number; before: CorrectionLabel | null; at: number };

const SAID: Record<CorrectionLabel, string> = { made: 'Make', missed: 'Miss', not_a_shot: 'Not a shot', cant_tell: "Can't tell" };

export function FilmReview({ source, only, onDone }: { source: ReviewSource; only?: number; onDone: (finished: boolean) => void }) {
  const [shots, setShots] = useState<Shot[] | null>(null);
  const [loaded, setLoaded] = useState<SessionDetail | null>(null);
  const [ids, setIds] = useState<number[]>([]);
  const [index, setIndex] = useState(0);
  const [skipped, setSkipped] = useState<ReadonlySet<number>>(new Set());
  const [history, setHistory] = useState<Call[]>([]);
  const [failed, setFailed] = useState<{ message: string; retry: () => void } | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [slow, setSlow] = useState(false);
  const [close, setClose] = useState(false);
  const [resting, setResting] = useState(false);
  const mounted = useRef(true);
  const restTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const navigation = useNavigation();
  // A ref, not state: two taps in the same frame must not both get through.
  const lock = useRef(false);
  const win = useWindowDimensions();
  const insets = useSafeAreaInsets();

  const load = useCallback(() => {
    setLoadError(null);
    source
      .load()
      .then((s) => {
        setLoaded(s);
        setShots(s.shots);
        setIds(only != null ? s.shots.filter((x) => x.shot_id === only).map((x) => x.shot_id) : s.shots.filter(isPending).map((x) => x.shot_id));
      })
      .catch((e) => setLoadError((e as Error).message));
  }, [source, only]);
  useEffect(load, [load]);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      if (restTimer.current) clearTimeout(restTimer.current);
    };
  }, []);

  if (!shots) {
    return (
      <Screen testID="screen-review">
        <ErrorBanner message={loadError} />
        {loadError ? <Button testID="review-reload" title="Try again" onPress={load} /> : <Loading />}
        <Button testID="review-close" title="Close" variant="ghost" onPress={() => onDone(false)} style={{ marginTop: space.md }} />
      </Screen>
    );
  }

  if (!ids.length) {
    return (
      <Screen testID="screen-review" contentStyle={{ paddingTop: space.xxl * 2 }}>
        <Text style={font.h1}>Nothing to call</Text>
        <Text style={[font.body, { color: colors.textMuted, marginVertical: space.lg }]}>Every shot in this session already has a call.</Text>
        <Button testID="review-close" title="See the recap" onPress={() => onDone(false)} />
      </Screen>
    );
  }

  const byId = new Map(shots.map((s) => [s.shot_id, s]));
  const shot = byId.get(ids[index])!;
  const stats = sessionStats(shots, loaded?.stats ?? null, loaded?.shots);
  const { clip, thumb } = source.media(shot);

  const apply = async (shotId: number, label: CorrectionLabel | null) => {
    if (lock.current) return false;
    lock.current = true;
    setSaving(true);
    setFailed(null);
    try {
      await source.save(shotId, label);
      setShots((prev) => prev!.map((x) => (x.shot_id === shotId ? { ...x, correction: label, final_outcome: finalOutcome({ outcome: x.outcome, correction: label }) } : x)));
      return true;
    } catch (e) {
      const message = (e as Error).message;
      AccessibilityInfo.announceForAccessibility(`Not saved. ${message}`);
      return message;
    } finally {
      lock.current = false;
      setSaving(false);
    }
  };

  const rest = () => {
    lock.current = true;
    setResting(true);
    restTimer.current = setTimeout(() => {
      lock.current = false;
      setResting(false);
    }, REST_MS);
  };

  const go = (called: ReadonlySet<number>, skip: ReadonlySet<number>, from: number) => {
    // The player may have left while a slow save was running. Do not pull them back.
    if (!mounted.current || !navigation.isFocused()) return;
    rest();
    const n = nextIndex(ids, called, skip, from);
    if (n === -1) onDone(ids.every((id) => called.has(id)));
    else setIndex(n);
  };
  // In a normal review only shots without a call are waiting. When one shot is opened, any answer ends it.
  const calledIds = () => new Set(ids.filter((id) => byId.get(id)!.correction != null));

  const call = async (label: CorrectionLabel) => {
    const at = index;
    const before = shot.correction;
    const r = await apply(shot.shot_id, label);
    if (r === true) {
      if (Platform.OS !== 'web') void Haptics.impactAsync(label === 'made' ? Haptics.ImpactFeedbackStyle.Medium : Haptics.ImpactFeedbackStyle.Light).catch(() => {});
      AccessibilityInfo.announceForAccessibility(`Shot ${shot.shot_id}: ${SAID[label]}`);
      setHistory((h) => [...h, { shotId: shot.shot_id, before, at }]);
      go(calledIds().add(shot.shot_id), skipped, at);
    } else if (typeof r === 'string') {
      setFailed({ message: `${SAID[label]} was not saved. ${r}`, retry: () => void call(label) });
    }
  };

  const skip = () => {
    if (lock.current) return;
    setFailed(null);
    const s = new Set(skipped).add(shot.shot_id);
    setSkipped(s);
    go(calledIds(), s, index);
  };

  const undo = async () => {
    const last = history[history.length - 1];
    if (!last) return;
    const r = await apply(last.shotId, last.before);
    if (r === true) {
      setHistory((h) => h.slice(0, -1));
      setIndex(last.at);
      AccessibilityInfo.announceForAccessibility(`Undone. Back to shot ${last.shotId}`);
    } else if (typeof r === 'string') {
      setFailed({ message: `Undo was not saved. ${r}`, retry: () => void undo() });
    }
  };

  // A single shot leaves as soon as it is called, so going back to no call needs its own button.
  const clear = async () => {
    const r = await apply(shot.shot_id, null);
    if (r === true) go(new Set(), skipped, index);
    else if (typeof r === 'string') setFailed({ message: `Your call was not cleared. ${r}`, retry: () => void clear() });
  };

  const busy = saving || resting;
  const wide = win.width > win.height;
  const panelW = wide ? Math.min(400, win.width * 0.48) : Math.min(win.width, 520);
  const R = Math.min(176, panelW / 2 - 18, win.height * (wide ? 0.32 : 0.215));
  const filmW = wide ? win.width - panelW - insets.left - insets.right : Math.min(win.width, 520);
  const filmH = wide ? win.height : source.portrait ? Math.min((filmW * 16) / 9, win.height) : win.height * 0.6;
  const why = source.why?.(shot) ?? null;

  const film = (
    <View style={{ width: wide && source.portrait ? (filmH * 9) / 16 : filmW, height: filmH, alignSelf: 'center', backgroundColor: '#05070A' }} testID="review-media">
      {clip ? (
        <FilmPlayer
          key={shot.shot_id}
          clip={clip}
          poster={thumb}
          slow={slow}
          zoom={close && source.rim ? source.rim : null}
          portrait={source.portrait}
          label={`Clip of shot ${shot.shot_id}`}
        />
      ) : (
        <View style={styles.noClip}>
          {thumb ? <Image source={thumb} style={{ width: filmW, height: filmW * 0.5625, marginBottom: 12 }} resizeMode="contain" accessibilityLabel={`One frame from shot ${shot.shot_id}`} /> : null}
          <Text style={[font.body, { textAlign: 'center', paddingHorizontal: 40 }]}>There is no clip for this shot. Skip it if you don't remember it.</Text>
        </View>
      )}
    </View>
  );

  const tools = (
    <View style={styles.tools}>
      {source.rim && clip ? <Tool testID="review-zoom" on={close} icon={close ? 'contract' : 'expand'} label={close ? 'Full court' : 'Rim'} onPress={() => setClose((v) => !v)} /> : null}
      {clip ? <Tool testID="review-slow" on={slow} icon="timer-outline" label="Slow" onPress={() => setSlow((v) => !v)} /> : null}
    </View>
  );

  const panel = (
    <View style={[styles.panel, { width: panelW, paddingBottom: insets.bottom }]}>
      {failed ? (
        <View style={styles.failed} testID="review-error" accessibilityRole="alert">
          <Text style={{ color: colors.text, flex: 1, fontSize: 14 }}>{failed.message}</Text>
          <Pressable testID="review-retry" accessibilityRole="button" onPress={failed.retry} style={styles.retry}>
            <Text style={{ color: colors.text, fontWeight: '700', textDecorationLine: 'underline' }}>Try again</Text>
          </Pressable>
        </View>
      ) : null}
      {ids.length > 1 ? (
        <ContactStrip
          frames={ids.map((id) => ({ id, thumb: source.media(byId.get(id)!).thumb, call: byId.get(id)!.correction }))}
          index={index}
          disabled={busy}
          onSelect={(i) => {
            setFailed(null);
            setIndex(i);
          }}
        />
      ) : null}
      <View style={styles.ask}>
        <View style={{ flex: 1 }}>
          <Text style={styles.question} maxFontSizeMultiplier={1.2} accessibilityRole="header">Did it go in?</Text>
          {why ? <Text style={[font.small, { color: colors.text }]} numberOfLines={2} maxFontSizeMultiplier={1.3} testID="review-reason">{why}</Text> : null}
        </View>
        <TextButton testID="review-cant-tell" title="Can't tell" disabled={busy} dim={saving} onPress={() => void call('cant_tell')} />
      </View>
      <View style={{ alignItems: 'center' }}>
        <CallPad radius={R} disabled={busy} onMiss={() => void call('missed')} onMake={() => void call('made')} onSkip={skip} />
        <View style={[styles.shoulder, { left: 12 }]}>
          {only != null ? (
            shot.correction != null ? <TextButton testID="review-clear" title="Clear call" disabled={busy} dim={saving} onPress={() => void clear()} /> : null
          ) : (
            <TextButton testID="review-undo" title="Undo" disabled={busy || !history.length} dim={saving || !history.length} onPress={() => void undo()} />
          )}
        </View>
        <View style={[styles.shoulder, { right: 12 }]}>
          <TextButton testID="review-not-a-shot" title="Not a shot" disabled={busy} dim={saving} onPress={() => void call('not_a_shot')} />
        </View>
      </View>
    </View>
  );

  const head = (
    <View style={[styles.head, { top: insets.top + 4, left: insets.left, width: filmW }]} pointerEvents="box-none">
      <View style={{ flex: 1 }}>
        <Text style={styles.title} maxFontSizeMultiplier={1.2} testID="review-title">Shot {shot.shot_id}</Text>
        <Text style={styles.sub} maxFontSizeMultiplier={1.3}>
          {ids.length > 1 ? `${index + 1} of ${ids.length}` : 'Change this call'}
          {source.tag ? `  ·  ${source.tag}` : ''}
        </Text>
      </View>
      <View style={{ alignItems: 'flex-end' }}>
        <Pressable testID="review-close" accessibilityRole="button" accessibilityLabel="Done, see the recap" onPress={() => onDone(false)} style={styles.done}>
          <Text style={{ color: colors.text, fontWeight: '700', fontSize: 16 }}>Done</Text>
        </Pressable>
        <Text style={styles.sub} maxFontSizeMultiplier={1.3} testID="review-tally">
          {stats.judged ? `${stats.made} of ${stats.judged}, ${fmtPct(stats.make_pct)}` : 'No shots judged yet'}
        </Text>
        <Text style={styles.sub} maxFontSizeMultiplier={1.3} testID="review-pending">{stats.pending} pending</Text>
      </View>
    </View>
  );

  if (wide) {
    return (
      <View style={[styles.root, { flexDirection: 'row', paddingLeft: insets.left, paddingRight: insets.right }]} testID="screen-review">
        <View style={{ width: filmW }}>
          {film}
          <View style={{ position: 'absolute', bottom: 12, left: 12 }}>{tools}</View>
        </View>
        <View style={{ flex: 1, justifyContent: 'flex-end', alignItems: 'center' }}>{panel}</View>
        {head}
      </View>
    );
  }
  return (
    <View style={[styles.root, { alignItems: 'center' }]} testID="screen-review">
      <View style={{ position: 'absolute', top: source.portrait ? insets.top + 16 : insets.top + 40 }}>{film}</View>
      <Svg style={styles.scrimTop} width="100%" height={150} pointerEvents="none">
        <Defs>
          <LinearGradient id="t" x1="0" y1="0" x2="0" y2="1">
            <Stop offset="0" stopColor={colors.bg} stopOpacity="0.85" />
            <Stop offset="1" stopColor={colors.bg} stopOpacity="0" />
          </LinearGradient>
        </Defs>
        <Rect width="100%" height="150" fill="url(#t)" />
      </Svg>
      {head}
      <View style={{ flex: 1 }} pointerEvents="none" />
      <View style={{ width: panelW, alignItems: 'flex-end', paddingRight: 14, paddingBottom: 8 }} pointerEvents="box-none">{tools}</View>
      {panel}
    </View>
  );
}

function Tool({ testID, icon, label, on, onPress }: { testID: string; icon: React.ComponentProps<typeof Ionicons>['name']; label: string; on: boolean; onPress: () => void }) {
  return (
    <Pressable testID={testID} accessibilityRole="switch" accessibilityState={{ checked: on }} accessibilityLabel={label} onPress={onPress} style={[styles.tool, on && { backgroundColor: colors.text }]}>
      <Ionicons name={icon} size={18} color={on ? colors.bg : colors.text} />
      <Text style={{ color: on ? colors.bg : colors.text, fontWeight: '700', fontSize: 14 }} maxFontSizeMultiplier={1.3}>{label}</Text>
    </Pressable>
  );
}

function TextButton({ testID, title, onPress, disabled, dim }: { testID: string; title: string; onPress: () => void; disabled?: boolean; dim?: boolean }) {
  return (
    <Pressable testID={testID} accessibilityRole="button" accessibilityState={{ disabled: !!disabled }} disabled={disabled} onPress={onPress} style={({ pressed }) => [styles.text, (pressed || dim) && { opacity: 0.45 }]}>
      <Text style={{ color: colors.text, fontSize: 15, fontWeight: '600' }} maxFontSizeMultiplier={1.3}>{title}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.bg },
  scrimTop: { position: 'absolute', top: 0, left: 0, right: 0 },
  head: { position: 'absolute', flexDirection: 'row', paddingHorizontal: 20 },
  title: { fontFamily: display.heavy, fontSize: 46, lineHeight: 50, color: colors.text, textTransform: 'uppercase' },
  sub: { fontSize: 14, fontWeight: '600', color: colors.text },
  done: { minHeight: 48, minWidth: 56, alignItems: 'flex-end', justifyContent: 'center' },
  noClip: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  tools: { flexDirection: 'row', gap: 8 },
  tool: { minHeight: 48, paddingHorizontal: 14, borderRadius: 24, flexDirection: 'row', alignItems: 'center', gap: 6, backgroundColor: 'rgba(11,13,16,0.82)' },
  panel: { backgroundColor: 'rgba(11,13,16,0.9)' },
  failed: { flexDirection: 'row', alignItems: 'center', gap: 12, backgroundColor: colors.missedDim, paddingHorizontal: 20, paddingVertical: 4 },
  retry: { minHeight: 48, justifyContent: 'center' },
  ask: { flexDirection: 'row', alignItems: 'center', paddingLeft: 20, paddingRight: 12, paddingTop: 8, paddingBottom: 10, minHeight: 64 },
  question: { fontFamily: display.heavy, fontSize: 34, lineHeight: 38, color: colors.text, textTransform: 'uppercase' },
  shoulder: { position: 'absolute', top: -6 },
  text: { minHeight: 48, minWidth: 48, paddingHorizontal: 8, justifyContent: 'center', alignItems: 'center' },
});
