import { Ionicons } from '@expo/vector-icons';
import * as Haptics from 'expo-haptics';
import { useNavigation } from 'expo-router';
import type { VideoSource } from 'expo-video';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { AccessibilityInfo, Image, ImageSourcePropType, Platform, Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import type { CorrectionLabel, SessionDetail, Shot } from '../../api/types';
import { fmtPct } from '../../lib/format';
import { finalOutcome, isPending, sessionStats } from '../../lib/stats';
import { colors, font, space, text } from '../../theme';
import { Button, ErrorBanner, Loading, Screen } from '../ui';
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
  /** Less than the window when something sits above this screen, such as the demo's bar. */
  const [rowH, setRowH] = useState(0);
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
  const panelW = wide ? Math.min(420, win.width * 0.5) : Math.min(win.width, 520);
  const room = wide ? win.width - panelW - insets.left - insets.right - 40 : Math.min(win.width, 520) - 40;
  // The film takes what the buttons leave, between a third and a half of the screen.
  const filmH = wide ? (rowH || win.height) - insets.top - insets.bottom - 32 : Math.max(200, Math.min(source.portrait ? (room * 16) / 9 : (room * 3) / 4, win.height * 0.42));
  // Beside the buttons an upright clip is shown whole. On a phone held sideways that would be tiny, so there it is cut.
  const filmW = wide && source.portrait ? Math.min(room, Math.max((filmH * 9) / 16, 400)) : room;
  const why = source.why?.(shot) ?? null;
  const pos = only != null ? 'Change this call' : `${index + 1} of ${ids.length}`;

  const film = (
    <View style={[styles.film, { width: filmW, height: filmH }]} testID="review-media">
      {clip ? (
        <FilmPlayer
          key={shot.shot_id}
          clip={clip}
          poster={thumb}
          slow={slow}
          rim={source.rim ?? null}
          close={close}
          portrait={source.portrait}
          label={`Clip of shot ${shot.shot_id}`}
        />
      ) : (
        <View style={styles.noClip}>
          {thumb ? <Image source={thumb} style={{ width: filmW, height: filmW * 0.5625, marginBottom: 12 }} resizeMode="contain" accessibilityLabel={`One frame from shot ${shot.shot_id}`} /> : null}
          <Text style={[font.body, { textAlign: 'center', paddingHorizontal: 32 }]}>There is no clip for this shot. Skip it if you don't remember it.</Text>
        </View>
      )}
      <View style={styles.tools} pointerEvents="box-none">
        {clip ? <Tool testID="review-slow" on={slow} label={slow ? '0.5×' : '1×'} a11y="Slow motion" onPress={() => setSlow((v) => !v)} /> : null}
        {source.rim && clip ? <Tool testID="review-zoom" on={close} label={close ? 'Full court' : 'Rim'} a11y="Close-up on the rim" onPress={() => setClose((v) => !v)} /> : null}
      </View>
    </View>
  );

  const panel = (
    <View style={{ width: wide ? panelW : '100%', paddingHorizontal: 20, paddingBottom: insets.bottom + 8 }}>
      {failed ? (
        <View style={styles.failed} testID="review-error" accessibilityRole="alert">
          <Text style={[font.small, { color: colors.text, flex: 1 }]}>{failed.message}</Text>
          <Pressable testID="review-retry" accessibilityRole="button" onPress={failed.retry} style={styles.retry}>
            <Text style={[font.bodyStrong, { textDecorationLine: 'underline' }]}>Try again</Text>
          </Pressable>
        </View>
      ) : null}
      <View style={styles.meta}>
        <Text style={font.small} testID="review-pending" maxFontSizeMultiplier={1.3}>
          {stats.pending} to call{source.tag ? ` · ${source.tag}` : ''}
        </Text>
        <Text style={font.small} testID="review-tally" maxFontSizeMultiplier={1.3}>
          {stats.judged ? `${stats.made} of ${stats.judged} judged · ${fmtPct(stats.make_pct)}` : 'No shots judged yet'}
        </Text>
      </View>
      <Text style={[font.title, { marginTop: 14 }]} maxFontSizeMultiplier={1.2} accessibilityRole="header">
        {why ? <Text testID="review-reason">{`${why.replace(/\.$/, '')}. `}</Text> : null}
        Did it go in?
      </Text>
      <View style={styles.calls}>
        <CallButton testID="review-missed" title="Miss" icon="close" disabled={busy} onPress={() => void call('missed')} />
        <CallButton testID="review-made" title="Make" icon="checkmark" disabled={busy} onPress={() => void call('made')} />
      </View>
      <View style={styles.texts}>
        {only != null ? (
          shot.correction != null ? <TextButton testID="review-clear" title="Clear call" disabled={busy} dim={saving} onPress={() => void clear()} /> : <View style={{ flex: 1 }} />
        ) : (
          <TextButton testID="review-undo" title="Undo" icon="arrow-undo-outline" disabled={busy || !history.length} dim={saving || !history.length} onPress={() => void undo()} />
        )}
        {only == null && ids.length > 1 ? <TextButton testID="review-skip" title="Skip" disabled={busy} dim={saving} onPress={skip} /> : null}
        <TextButton testID="review-cant-tell" title="Can't tell" disabled={busy} dim={saving} onPress={() => void call('cant_tell')} />
        <TextButton testID="review-not-a-shot" title="Not a shot" disabled={busy} dim={saving} onPress={() => void call('not_a_shot')} />
      </View>
    </View>
  );

  const head = (
    <View style={styles.head}>
      <Pressable testID="review-close" accessibilityRole="button" accessibilityLabel="Done, see the recap" onPress={() => onDone(false)} style={styles.close}>
        <Ionicons name="close" size={22} color={colors.text} />
      </Pressable>
      <Text style={[font.h3, { flex: 1, textAlign: 'center' }]} maxFontSizeMultiplier={1.2} testID="review-title" accessibilityLabel={`Shot ${shot.shot_id}`}>
        Call the shot
      </Text>
      <Text style={[font.small, { minWidth: 48, textAlign: 'right' }]} maxFontSizeMultiplier={1.2}>{pos}</Text>
    </View>
  );

  const strip =
    ids.length > 1 ? (
      <ContactStrip
        frames={ids.map((id) => ({ id, thumb: source.media(byId.get(id)!).thumb, call: byId.get(id)!.correction }))}
        index={index}
        disabled={busy}
        onSelect={(i) => {
          setFailed(null);
          setIndex(i);
        }}
      />
    ) : null;

  if (wide) {
    return (
      <View onLayout={(e) => setRowH(e.nativeEvent.layout.height)} style={[styles.root, { flexDirection: 'row', justifyContent: 'center', paddingLeft: insets.left + 20, paddingRight: insets.right, paddingTop: insets.top + 16 }]} testID="screen-review">
        {film}
        <View style={{ width: panelW }}>
          <View style={{ paddingHorizontal: 20 }}>
            {head}
            {strip}
          </View>
          <View style={{ flex: 1 }} />
          {panel}
        </View>
      </View>
    );
  }
  return (
    <View style={[styles.root, { paddingTop: insets.top }]} testID="screen-review">
      <View style={{ paddingHorizontal: 20 }}>
        {head}
        {strip}
      </View>
      <View style={{ alignItems: 'center', marginTop: 14 }}>{film}</View>
      <View style={{ flex: 1 }} />
      {panel}
    </View>
  );
}

function CallButton({ testID, title, icon, disabled, onPress }: { testID: string; title: string; icon: React.ComponentProps<typeof Ionicons>['name']; disabled: boolean; onPress: () => void }) {
  return (
    <Pressable
      testID={testID}
      accessibilityRole="button"
      accessibilityLabel={title}
      accessibilityState={{ disabled }}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [styles.call, pressed && { transform: [{ scale: 0.97 }], backgroundColor: colors.surfaceAlt }]}
    >
      <Ionicons name={icon} size={24} color={colors.text} />
      <Text style={styles.callText} maxFontSizeMultiplier={1.15}>{title}</Text>
    </Pressable>
  );
}

function Tool({ testID, label, a11y, on, onPress }: { testID: string; label: string; a11y: string; on: boolean; onPress: () => void }) {
  return (
    <Pressable testID={testID} accessibilityRole="switch" accessibilityState={{ checked: on }} accessibilityLabel={a11y} onPress={onPress} style={[styles.tool, on && { backgroundColor: colors.text }]}>
      <Text style={[font.bodyStrong, { color: on ? colors.bg : '#FFFFFF' }]} maxFontSizeMultiplier={1.2}>{label}</Text>
    </Pressable>
  );
}

function TextButton({ testID, title, icon, onPress, disabled, dim }: { testID: string; title: string; icon?: React.ComponentProps<typeof Ionicons>['name']; onPress: () => void; disabled?: boolean; dim?: boolean }) {
  return (
    <Pressable testID={testID} accessibilityRole="button" accessibilityState={{ disabled: !!disabled }} disabled={disabled} onPress={onPress} style={({ pressed }) => [styles.text, (pressed || dim) && { opacity: 0.45 }]}>
      {icon ? <Ionicons name={icon} size={16} color={colors.textMuted} /> : null}
      <Text style={[font.body, { color: colors.textMuted, fontFamily: text.medium }]} maxFontSizeMultiplier={1.3}>{title}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.bg },
  head: { flexDirection: 'row', alignItems: 'center', gap: 8, minHeight: 64 },
  close: { width: 48, height: 48, borderRadius: 24, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.surface },
  film: { borderRadius: 16, overflow: 'hidden', backgroundColor: colors.film },
  noClip: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  tools: { position: 'absolute', top: 12, left: 12, flexDirection: 'row', gap: 6 },
  tool: { minHeight: 48, minWidth: 48, paddingHorizontal: 16, borderRadius: 24, alignItems: 'center', justifyContent: 'center', backgroundColor: 'rgba(0,0,0,0.6)' },
  failed: { flexDirection: 'row', alignItems: 'center', gap: 12, backgroundColor: colors.dangerDim, borderRadius: 10, paddingHorizontal: 12, marginTop: 8 },
  retry: { minHeight: 48, justifyContent: 'center' },
  meta: { flexDirection: 'row', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8, marginTop: 10 },
  texts: { flexDirection: 'row', marginTop: 8 },
  calls: { flexDirection: 'row', gap: 12, marginTop: 18 },
  call: { flex: 1, minHeight: 72, borderRadius: 16, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 12, backgroundColor: colors.surface, borderWidth: 1.5, borderColor: colors.outline },
  callText: { fontFamily: text.semibold, fontSize: 20, color: colors.text },
  text: { flex: 1, minHeight: 48, flexDirection: 'row', gap: 6, paddingHorizontal: 4, justifyContent: 'center', alignItems: 'center' },
});
