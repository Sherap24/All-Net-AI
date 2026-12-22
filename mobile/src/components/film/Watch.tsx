import { Ionicons } from '@expo/vector-icons';
import { useEvent } from 'expo';
import * as Haptics from 'expo-haptics';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { AccessibilityInfo, AppState, Platform, Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { addMark, type Call, clock, type FilmMeta, type Mark, neighbour, nextWaiting, setCall, shotWindow, type Speed, speedsFor, tally, tallyLine } from '../../film/model';
import type { Film } from '../../film/store';
import { fmtDate } from '../../lib/format';
import { colors, display } from '../../theme';
import type { IconName } from '../ui';
import { FilmStage } from './FilmStage';
import { Timeline } from './Timeline';
import { useFilmPlayer } from './useFilm';

const SAID: Record<Call, string> = { made: 'Make', missed: 'Miss' };

/**
 * The player's own video: slow it down, step through it, come in close on the rim, and mark each
 * shot as it lands. Opening a marked shot repeats just that shot.
 */
export function Watch({
  film,
  change,
  error,
  startClose,
  startReview,
  onFind,
  onBack,
  onMarkRim,
  onDelete,
}: {
  film: Film;
  change: (c: Partial<FilmMeta>) => Promise<boolean>;
  error: string | null;
  /** Open on the rim, right after it was marked. */
  startClose: boolean;
  /** Go straight to the first shot without a call. */
  startReview: boolean;
  /** Search the video for shots. Null where that is not possible. */
  onFind: (() => void) | null;
  onBack: () => void;
  onMarkRim: () => void;
  onDelete: () => void;
}) {
  const { player, status } = useFilmPlayer(film, change);
  const { isPlaying } = useEvent(player, 'playingChange', { isPlaying: player.playing });
  const win = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const [rate, setRate] = useState(1);
  const [close, setClose] = useState(startClose && film.rim !== null);
  /** The shot being repeated, or null while watching the whole video. */
  const [shotId, setShotId] = useState<number | null>(() => (startReview ? (nextWaiting(film.marks, -1)?.id ?? null) : null));
  /** What the last tap did, so it can be undone. */
  const [undo, setUndo] = useState<{ marks: Mark[]; said: string; shotId: number | null } | null>(null);

  const { marks } = film;
  const durationS = film.durationS ?? player.duration;
  const at = marks.findIndex((m) => m.id === shotId);
  const shot = at === -1 ? null : marks[at];
  const speeds = speedsFor(film.fps);

  useEffect(() => {
    player.playbackRate = rate;
  }, [player, rate, status]);

  // Leaving the app stops the video; coming back leaves it where it was.
  useEffect(() => {
    const sub = AppState.addEventListener('change', (s) => {
      if (s !== 'active') player.pause();
    });
    return () => sub.remove();
  }, [player]);

  const range = useRef<{ start: number; end: number } | null>(null);
  range.current = shot ? shotWindow(shot.t, durationS) : null;
  useEffect(() => {
    const back = () => {
      const r = range.current;
      if (!r) return;
      player.currentTime = r.start;
      player.play();
    };
    const time = player.addListener('timeUpdate', (e) => {
      if (range.current && player.playing && e.currentTime >= range.current.end) back();
    });
    const end = player.addListener('playToEnd', back);
    return () => {
      time.remove();
      end.remove();
    };
  }, [player]);

  // Opened on a shot: start it as soon as the video is ready.
  const started = useRef(false);
  useEffect(() => {
    if (status !== 'readyToPlay' || started.current) return;
    started.current = true;
    if (range.current) {
      player.currentTime = range.current.start;
      player.play();
    }
  }, [player, status]);

  const open = (m: Mark, keepUndo = false) => {
    if (!keepUndo) setUndo(null);
    setShotId(m.id);
    player.currentTime = shotWindow(m.t, durationS).start;
    player.play();
  };
  const wholeVideo = useCallback(() => setShotId(null), []);

  const toggle = () => {
    if (player.playing) return player.pause();
    if (!shot && durationS > 0 && player.currentTime >= durationS - 0.05) player.currentTime = 0;
    player.play();
  };
  const step = (dir: -1 | 1) => {
    player.pause();
    const t = player.currentTime + dir / (film.fps ?? 30);
    player.currentTime = Math.max(0, durationS > 0 ? Math.min(durationS, t) : t);
  };
  const jump = (dir: -1 | 1) => neighbour(marks, shot ? { id: shot.id } : { t: player.currentTime }, dir);

  const call = async (c: Call) => {
    const before = marks;
    const next = shot ? { marks: setCall(marks, shot.id, c), id: shot.id } : addMark(marks, player.currentTime, c);
    const m = next.marks.find((x) => x.id === next.id)!;
    if (Platform.OS !== 'web') void Haptics.impactAsync(c === 'made' ? Haptics.ImpactFeedbackStyle.Medium : Haptics.ImpactFeedbackStyle.Light).catch(() => {});
    const said = `${SAID[c]} at ${clock(m.t)}`;
    // The next shot opens at once, so say which one this was about.
    setUndo({ marks: before, said: shot && shot.call === null ? `Last one: ${SAID[c]}` : said, shotId });
    AccessibilityInfo.announceForAccessibility(said);
    // Going through the shots: on to the next one. Changing an earlier call stays where it is.
    if (shot && shot.call === null) goOn(next.marks, shot.t);
    if (!(await change({ marks: next.marks }))) setUndo(null);
  };
  const goOn = (left: Mark[], t: number) => {
    const n = nextWaiting(left, t);
    if (n) return open(n, true);
    setShotId(null);
    player.pause();
  };
  const removeShot = () => {
    if (!shot) return;
    const left = marks.filter((m) => m.id !== shot.id);
    setUndo({ marks, said: shot.call === null ? 'Last one: not a shot' : 'Shot removed', shotId });
    if (shot.call === null) goOn(left, shot.t);
    else setShotId(null);
    void change({ marks: left });
  };

  const { shots, waiting } = tally(marks);
  const wide = win.width > win.height;
  const line = error ?? (undo ? undo.said : shot ? (shot.call ? `${SAID[shot.call]} at ${clock(shot.t)}, on repeat` : 'Did it go in?') : shots ? 'Tap when a shot lands' : 'Watch, and tap when a shot lands');

  const stage = (
    <View style={{ flex: 1 }}>
      <FilmStage player={player} status={status} picture={{ w: film.width ?? 16, h: film.height ?? 9 }} rim={close ? film.rim : null}>
        {() => <Pressable testID="film-tap" accessibilityRole="button" accessibilityLabel={isPlaying ? 'Pause' : 'Play'} onPress={toggle} style={StyleSheet.absoluteFill} />}
      </FilmStage>
      <View style={[styles.tools, wide && { bottom: insets.bottom + 10 }]} pointerEvents="box-none">
        {close ? <Pill testID="film-move-rim" icon="move" label="Move" onPress={onMarkRim} /> : null}
        <Pill
          testID="film-rim"
          icon={close ? 'contract' : 'expand'}
          label={close ? 'Full court' : 'Rim'}
          on={close}
          onPress={() => (film.rim ? setClose((v) => !v) : onMarkRim())}
        />
      </View>
    </View>
  );

  const head = (
    <View style={styles.head}>
      <IconButton testID="film-back" icon="chevron-back" label="Back to your videos" onPress={onBack} />
      <View style={{ flex: 1 }}>
        <Text style={styles.title} maxFontSizeMultiplier={1.2} numberOfLines={1} testID="film-title">{shot ? `Shot ${at + 1} of ${shots}` : fmtDate(film.createdAt)}</Text>
        <Text style={styles.sub} maxFontSizeMultiplier={1.3} numberOfLines={1} testID="film-tally">{tallyLine(marks)}</Text>
      </View>
      {shot ? null : (
        <IconButton testID="film-delete" icon="trash-outline" label="Delete this video" onPress={onDelete} />
      )}
    </View>
  );

  const prev = jump(-1);
  const next = jump(1);
  const controls = (
    <View style={{ paddingBottom: insets.bottom + 8 }}>
      <Timeline player={player} durationS={durationS} marks={marks} onSeek={wholeVideo} />
      <View style={styles.transport}>
        <IconButton testID="film-prev" icon="play-skip-back" label="Previous shot" disabled={!prev} onPress={() => prev && open(prev)} />
        <IconButton testID="film-step-back" icon="caret-back" label="Back one frame" onPress={() => step(-1)} />
        <IconButton testID="film-play" icon={isPlaying ? 'pause' : 'play'} label={isPlaying ? 'Pause' : 'Play'} big onPress={toggle} />
        <IconButton testID="film-step" icon="caret-forward" label="Forward one frame" onPress={() => step(1)} />
        <IconButton testID="film-next" icon="play-skip-forward" label="Next shot" disabled={!next} onPress={() => next && open(next)} />
      </View>
      <View style={styles.speeds} accessibilityRole="radiogroup" accessibilityLabel="Speed">
        {speeds.map((s) => (
          <SpeedButton key={s.rate} s={s} on={s.rate === rate} onPress={() => setRate(s.rate)} />
        ))}
      </View>
      <View style={styles.say}>
        <Text style={styles.line} maxFontSizeMultiplier={1.3} numberOfLines={2} accessibilityLiveRegion="polite" testID="film-line">{line}</Text>
        {undo ? (
          <Pressable
            testID="film-undo"
            accessibilityRole="button"
            onPress={() => {
              setUndo(null);
              void change({ marks: undo.marks });
              const m = undo.marks.find((x) => x.id === undo.shotId);
              if (m) open(m);
            }}
            style={styles.textButton}
          >
            <Text style={styles.link} maxFontSizeMultiplier={1.3}>Undo</Text>
          </Pressable>
        ) : !shot && waiting ? (
          <TextButton testID="film-review" title={`Call ${waiting} ${waiting === 1 ? 'shot' : 'shots'}`} onPress={() => open(nextWaiting(marks, -1)!)} />
        ) : !shot && onFind && film.rim && !film.searched ? (
          <TextButton testID="film-find" title="Find my shots" onPress={onFind} />
        ) : null}
        {shot ? <TextButton testID="film-remove-shot" title="Not a shot" onPress={removeShot} /> : null}
        {shot && !undo ? (
          <Pressable testID="film-whole" accessibilityRole="button" onPress={wholeVideo} style={styles.textButton}>
            <Text style={styles.link} maxFontSizeMultiplier={1.3}>Whole video</Text>
          </Pressable>
        ) : null}
      </View>
      <View style={styles.calls}>
        <CallButton call="missed" on={shot?.call === 'missed'} onPress={() => void call('missed')} />
        <CallButton call="made" on={shot?.call === 'made'} onPress={() => void call('made')} />
      </View>
    </View>
  );

  if (wide) {
    return (
      <View style={[styles.root, { flexDirection: 'row', paddingLeft: insets.left, paddingRight: insets.right }]} testID="screen-film">
        {stage}
        <View style={{ width: Math.min(380, win.width * 0.45), justifyContent: 'space-between', paddingTop: insets.top }}>
          {head}
          {controls}
        </View>
      </View>
    );
  }
  return (
    <View style={[styles.root, { paddingTop: insets.top }]} testID="screen-film">
      {head}
      {stage}
      <View style={{ width: '100%', maxWidth: 520, alignSelf: 'center' }}>{controls}</View>
    </View>
  );
}

function TextButton({ testID, title, onPress }: { testID: string; title: string; onPress: () => void }) {
  return (
    <Pressable testID={testID} accessibilityRole="button" onPress={onPress} style={styles.textButton}>
      <Text style={styles.link} maxFontSizeMultiplier={1.3}>{title}</Text>
    </Pressable>
  );
}

function IconButton({ testID, icon, label, onPress, disabled, big }: { testID: string; icon: IconName; label: string; onPress: () => void; disabled?: boolean; big?: boolean }) {
  return (
    <Pressable
      testID={testID}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: !!disabled }}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [styles.icon, big && styles.play, (pressed || disabled) && { opacity: 0.35 }]}
    >
      <Ionicons name={icon} size={big ? 30 : 24} color={big ? colors.bg : colors.text} />
    </Pressable>
  );
}

function SpeedButton({ s, on, onPress }: { s: Speed; on: boolean; onPress: () => void }) {
  return (
    <Pressable testID={`film-speed-${s.label.replace('/', '-')}`} accessibilityRole="radio" accessibilityLabel={s.spoken} accessibilityState={{ checked: on }} onPress={onPress} style={[styles.speed, on && { backgroundColor: colors.text }]}>
      <Text style={[styles.speedText, on && { color: colors.bg }]} maxFontSizeMultiplier={1.3}>{s.label}</Text>
    </Pressable>
  );
}

function Pill({ testID, icon, label, on, onPress }: { testID: string; icon: IconName; label: string; on?: boolean; onPress: () => void }) {
  return (
    <Pressable testID={testID} accessibilityRole="button" accessibilityLabel={label} onPress={onPress} style={[styles.pill, on && { backgroundColor: colors.text }]}>
      <Ionicons name={icon} size={18} color={on ? colors.bg : colors.text} />
      <Text style={{ color: on ? colors.bg : colors.text, fontWeight: '700', fontSize: 14 }} maxFontSizeMultiplier={1.3}>{label}</Text>
    </Pressable>
  );
}

function CallButton({ call, on, onPress }: { call: Call; on: boolean; onPress: () => void }) {
  return (
    <Pressable
      testID={`film-${call}`}
      accessibilityRole="button"
      accessibilityLabel={SAID[call]}
      accessibilityState={{ selected: on }}
      onPress={onPress}
      style={({ pressed }) => [styles.call, { backgroundColor: pressed ? colors.text : call === 'made' ? colors.made : colors.missed }]}
    >
      <Ionicons name={call === 'made' ? 'checkmark' : 'close'} size={24} color={colors.onAccent} />
      <Text style={styles.callText} maxFontSizeMultiplier={1.2}>{SAID[call]}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.bg },
  head: { flexDirection: 'row', alignItems: 'center', paddingHorizontal: 8, paddingBottom: 6 },
  title: { fontFamily: display.heavy, fontSize: 28, lineHeight: 32, color: colors.text, textTransform: 'uppercase' },
  sub: { fontSize: 13, fontWeight: '600', color: colors.textMuted },
  icon: { width: 48, height: 48, alignItems: 'center', justifyContent: 'center' },
  play: { width: 60, height: 60, borderRadius: 30, backgroundColor: colors.text },
  tools: { position: 'absolute', right: 12, bottom: 10, flexDirection: 'row', gap: 8 },
  pill: { minHeight: 48, paddingHorizontal: 14, borderRadius: 24, flexDirection: 'row', alignItems: 'center', gap: 6, backgroundColor: colors.surfaceAlt },
  transport: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 20 },
  speeds: { flexDirection: 'row', marginHorizontal: 20, marginTop: 8, gap: 2 },
  speed: { flex: 1, minHeight: 48, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.surfaceAlt },
  speedText: { fontSize: 16, fontWeight: '700', color: colors.text },
  say: { flexDirection: 'row', alignItems: 'center', minHeight: 48, paddingLeft: 20, paddingRight: 12 },
  line: { flex: 1, fontSize: 15, color: colors.text },
  textButton: { minHeight: 48, minWidth: 48, paddingHorizontal: 8, justifyContent: 'center', alignItems: 'center' },
  link: { fontSize: 15, fontWeight: '700', color: colors.text, textDecorationLine: 'underline' },
  calls: { flexDirection: 'row', gap: 2, paddingHorizontal: 20 },
  call: { flex: 1, minHeight: 64, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8 },
  callText: { fontFamily: display.heavy, fontSize: 28, lineHeight: 32, color: colors.onAccent, textTransform: 'uppercase' },
});
