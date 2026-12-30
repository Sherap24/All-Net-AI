import { Ionicons } from '@expo/vector-icons';
import { useEvent } from 'expo';
import * as Haptics from 'expo-haptics';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { AccessibilityInfo, AppState, Platform, Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { canSaveClips, saveClip } from '../../film/clips';
import { addMark, type Call, clock, type FilmMeta, isChanged, type Mark, neighbour, nextWaiting, removeMark, setCall, shotWindow, type Speed, speedsFor, tally, tallyLine } from '../../film/model';
import type { Film } from '../../film/store';
import { fmtDate } from '../../lib/format';
import { colors, display, text } from '../../theme';
import { CallPad } from '../review/CallPad';
import { ShotMark } from '../score/ShotMarks';
import { FilmStage } from './FilmStage';
import { ChangedMark, IconButton, Pill, Scrim, TextButton } from './parts';
import { Timeline } from './Timeline';
import { useFilmPlayer } from './useFilm';

const SAID: Record<Call, string> = { made: 'Make', missed: 'Miss' };
const ICON = { made: 'checkmark', missed: 'close' } as const;
/** Width of a shot in the strip. */
const CHIP = 50;
/** After an answer opens the next shot, ignore answers this long, so a double tap does not answer that one unseen. */
const REST_MS = 350;

/**
 * The player's own video: slow it down, step through it, come in close on the rim, and mark each
 * shot as it lands. Opening a shot repeats just that shot.
 */
export function Watch({
  film,
  change,
  error,
  startClose,
  startReview,
  startShot,
  only,
  onFind,
  onBack,
  onMarkRim,
  onRecap,
  onDelete,
}: {
  film: Film;
  change: (c: Partial<FilmMeta>) => Promise<boolean>;
  error: string | null;
  /** Open on the rim, right after it was marked. */
  startClose: boolean;
  /** Go straight to the first shot without a call. */
  startReview: boolean;
  /** Open on this shot. */
  startShot: number | null;
  /** Go through the makes, or the misses, only. */
  only: Call | null;
  /** Search the video for shots. Null where that is not possible. */
  onFind: (() => void) | null;
  onBack: () => void;
  onMarkRim: () => void;
  /** The session's numbers, also where calling ends once nothing is left. */
  onRecap: () => void;
  onDelete: () => void;
}) {
  const { player, status } = useFilmPlayer(film, change);
  const { isPlaying: moving } = useEvent(player, 'playingChange', { isPlaying: player.playing });
  /** Jumping back to repeat a shot stops the player for a moment. The button should not blink then. */
  const [turning, setTurning] = useState(false);
  const isPlaying = moving || turning;
  useEffect(() => {
    if (moving) setTurning(false);
  }, [moving]);
  const win = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const [rate, setRate] = useState(1);
  const [close, setClose] = useState(startClose && film.rim !== null);
  /** The shot being repeated, or null while watching the whole video. */
  const [shotId, setShotId] = useState<number | null>(() => (startReview ? (nextWaiting(film.marks, -1)?.id ?? null) : startShot));
  /** What the last tap did, so it can be undone. */
  const [undo, setUndo] = useState<{ marks: Mark[]; removed: Mark[]; said: string; shotId: number | null } | null>(null);

  /** Fixed on opening, so changing a call doesn't take the shot out of the player's hands. */
  const [group] = useState(() => (only ? new Set(film.marks.filter((m) => m.call === only).map((m) => m.id)) : null));

  const { marks } = film;
  const listed = group ? marks.filter((m) => group.has(m.id)) : marks;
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
      if (s === 'active') return;
      setTurning(false);
      player.pause();
    });
    return () => sub.remove();
  }, [player]);

  const range = useRef<{ start: number; end: number } | null>(null);
  range.current = shot ? shotWindow(shot.t, durationS) : null;
  useEffect(() => {
    const back = () => {
      const r = range.current;
      if (!r) return;
      setTurning(true);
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
  const wholeVideo = useCallback(() => {
    setTurning(false);
    setShotId(null);
  }, []);

  /** Stops, also when the shot was just being repeated. Otherwise the next tap on Play would do nothing. */
  const halt = () => {
    setTurning(false);
    player.pause();
  };

  const toggle = () => {
    if (player.playing || turning) {
      setTurning(false);
      return player.pause();
    }
    if (!shot && durationS > 0 && player.currentTime >= durationS - 0.05) player.currentTime = 0;
    player.play();
  };
  const step = (dir: -1 | 1) => {
    setTurning(false);
    player.pause();
    const t = player.currentTime + dir / (film.fps ?? 30);
    player.currentTime = Math.max(0, durationS > 0 ? Math.min(durationS, t) : t);
  };
  const jump = (dir: -1 | 1) => neighbour(shot ? listed : marks, shot ? { id: shot.id } : { t: player.currentTime }, dir);

  // A ref for the tap itself, state so the buttons say so too.
  const resting = useRef(false);
  const [rests, setRests] = useState(false);
  const restTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => {
    if (restTimer.current) clearTimeout(restTimer.current);
  }, []);
  const rest = () => {
    resting.current = true;
    setRests(true);
    restTimer.current = setTimeout(() => {
      resting.current = false;
      setRests(false);
    }, REST_MS);
  };

  const call = async (c: Call) => {
    if (resting.current) return;
    const before = marks;
    const next = shot ? { marks: setCall(marks, shot.id, c), id: shot.id } : addMark(marks, player.currentTime, c);
    const m = next.marks.find((x) => x.id === next.id)!;
    if (Platform.OS !== 'web') void Haptics.impactAsync(c === 'made' ? Haptics.ImpactFeedbackStyle.Medium : Haptics.ImpactFeedbackStyle.Light).catch(() => {});
    const said = `${SAID[c]} at ${clock(m.t)}`;
    // The next shot opens at once, so say which one this was about.
    setUndo({ marks: before, removed: film.removed, said: shot && shot.call === null ? `Last one: ${SAID[c]}` : said, shotId });
    AccessibilityInfo.announceForAccessibility(said);
    // Going through the shots: on to the next one. Changing an earlier call stays where it is.
    const going = shot !== null && shot.call === null;
    const n = going ? nextWaiting(next.marks, shot.t) : null;
    if (going) rest();
    if (n) open(n, true);
    else if (going) halt();
    const saved = await change({ marks: next.marks });
    if (!saved) setUndo(null);
    else if (going && !n) onRecap();
  };
  const removeShot = async () => {
    if (!shot || resting.current) return;
    if (shot.call === null) rest();
    const { marks: left, removed } = removeMark(film, shot.id);
    setUndo({ marks, removed: film.removed, said: shot.call === null ? 'Last one: not a shot' : 'Shot removed', shotId });
    const n = shot.call === null ? nextWaiting(left, shot.t) : null;
    if (n) open(n, true);
    else {
      setShotId(null);
      if (shot.call === null) halt();
    }
    const saved = await change({ marks: left, removed });
    if (saved && shot.call === null && !n && left.length) onRecap();
  };

  /** Saves the shot at the speed it is playing at. `saved` is what to say about it. */
  const [saved, setSaved] = useState<string | null>(null);
  const saving = useRef(false);
  useEffect(() => setSaved(null), [shotId, rate]);
  const save = async (m: Mark) => {
    if (saving.current) return;
    saving.current = true;
    setUndo(null);
    setSaved('Saving the clip');
    const speed = speeds.find((s) => s.rate === rate);
    try {
      await saveClip(film, m, rate);
      setSaved(`Clip saved to your gallery${rate === 1 || !speed ? '' : `, at ${speed.label} speed`}`);
    } catch {
      setSaved('The clip could not be saved. Free up some space and try again.');
    } finally {
      saving.current = false;
    }
  };

  const { shots, waiting, called } = tally(marks);
  const wide = win.width > win.height;
  /** Waiting for a call, as opposed to watching the whole video or a shot that has one. */
  const asking = shot !== null && shot.call === null;
  const note = error ?? undo?.said ?? saved;
  const line = note ?? (shot?.call ? `${SAID[shot.call]} at ${clock(shot.t)}${isChanged(shot) ? `, app said ${SAID[shot.app as Call].toLowerCase()}` : ', on repeat'}` : shots ? 'Tap when a shot lands' : 'Watch, and tap when a shot lands');
  const panelW = wide ? Math.min(400, Math.max(330, win.width * 0.45)) : Math.min(win.width, 520);
  const [headH, setHeadH] = useState(84);

  const head = (
    <View style={[styles.head, { top: insets.top }]} onLayout={(e) => setHeadH(e.nativeEvent.layout.height)}>
      <IconButton testID="film-back" icon="chevron-back" label="Go back" onPress={onBack} />
      <View style={{ flex: 1 }}>
        <Text style={styles.title} allowFontScaling={false} numberOfLines={1} adjustsFontSizeToFit testID="film-title">
          {shot ? `Shot ${at + 1}` : fmtDate(film.createdAt)}
          {shot ? <Text style={styles.of}>{` of ${shots}`}</Text> : null}
        </Text>
        <Text style={styles.sub} maxFontSizeMultiplier={1.3} numberOfLines={1} testID="film-tally">{tallyLine(marks)}</Text>
      </View>
      {!shot ? (
        <IconButton testID="film-delete" icon="trash-outline" label="Delete this video" onPress={onDelete} />
      ) : asking ? null : (
        <>
          {canSaveClips ? <IconButton testID="film-save-clip" icon="download-outline" label="Save this shot to your gallery, at this speed" onPress={() => void save(shot)} /> : null}
          <IconButton testID="film-remove-shot" icon="trash-outline" label="Not a shot, remove it" onPress={() => void removeShot()} />
        </>
      )}
    </View>
  );

  const stage = (
    <View style={{ flex: 1 }}>
      {/* Close on the rim there is nothing to miss under the title. The full picture starts below it. */}
      <View style={{ flex: 1, paddingTop: close ? 0 : insets.top + headH }}>
        <FilmStage player={player} status={status} picture={{ w: film.width ?? 16, h: film.height ?? 9 }} rim={close ? (shot?.rim ?? film.rim) : null}>
          {() => <Pressable testID="film-tap" accessibilityRole="button" accessibilityLabel={isPlaying ? 'Pause' : 'Play'} onPress={toggle} style={StyleSheet.absoluteFill} />}
        </FilmStage>
      </View>
      {close ? <Scrim edge="top" height={insets.top + headH + 40} /> : null}
      {head}
      <View style={[styles.tools, wide && { bottom: insets.bottom + 10 }]} pointerEvents="box-none">
        {shot ? <Pill testID="film-whole" icon="film-outline" label="Whole video" onPress={wholeVideo} /> : null}
        {close ? <Pill testID="film-move-rim" icon="move" label="Move the rim" bare onPress={onMarkRim} /> : null}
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

  const prev = jump(-1);
  const next = jump(1);
  const skipTo = (dir: -1 | 1) => {
    const m = dir === -1 ? prev : next;
    return <IconButton testID={dir === -1 ? 'film-prev' : 'film-next'} icon={dir === -1 ? 'play-skip-back' : 'play-skip-forward'} label={dir === -1 ? 'Previous shot' : 'Next shot'} disabled={!m} onPress={() => m && open(m)} />;
  };
  const undoButton = undo ? (
    <TextButton
      testID="film-undo"
      title="Undo"
      onPress={() => {
        setUndo(null);
        void change({ marks: undo.marks, removed: undo.removed });
        const m = undo.marks.find((x) => x.id === undo.shotId);
        if (m) open(m);
      }}
    />
  ) : null;
  const recapButton = called ? <TextButton testID="film-recap" title="Recap" onPress={onRecap} /> : null;

  const controls = (
    <View style={{ paddingBottom: asking ? insets.bottom : insets.bottom + 10 }}>
      {shot && !asking ? (
        <ShotStrip marks={marks} listed={listed} current={shot.id} onOpen={open} />
      ) : (
        <Timeline player={player} durationS={durationS} marks={marks} onSeek={wholeVideo} />
      )}
      <View style={styles.transport}>
        <View style={{ flexDirection: 'row', alignItems: 'center', marginLeft: -10 }}>
          <IconButton testID="film-step-back" icon="caret-back" label="Back one frame" onPress={() => step(-1)} />
          <IconButton testID="film-play" icon={isPlaying ? 'pause' : 'play'} label={isPlaying ? 'Pause' : 'Play'} big onPress={toggle} />
          <IconButton testID="film-step" icon="caret-forward" label="Forward one frame" onPress={() => step(1)} />
        </View>
        <View style={styles.speeds} accessibilityRole="radiogroup" accessibilityLabel="Speed">
          {speeds.map((s) => (
            <SpeedButton key={s.rate} s={s} on={s.rate === rate} onPress={() => setRate(s.rate)} />
          ))}
        </View>
      </View>
      {asking ? (
        <>
          <View style={styles.say}>
            <View style={{ flex: 1 }}>
              <Text style={styles.question} maxFontSizeMultiplier={1.2} accessibilityRole="header">Did it go in?</Text>
              {note || shot.app ? <Text style={styles.sub} maxFontSizeMultiplier={1.3} numberOfLines={2} accessibilityLiveRegion="polite" testID="film-line">{note ?? 'The app could not tell.'}</Text> : null}
            </View>
            {undoButton ?? recapButton}
          </View>
          <View style={{ alignItems: 'center' }}>
            <CallPad disabled={rests} onMiss={() => void call('missed')} onMake={() => void call('made')} onSkip={() => void removeShot()} middle={{ title: 'Not a shot', label: 'Not a shot' }} ids={{ miss: 'film-missed', make: 'film-made', middle: 'film-remove-shot' }} left={skipTo(-1)} right={skipTo(1)} />
          </View>
        </>
      ) : (
        <>
          <View style={styles.say}>
            <Text style={styles.line} maxFontSizeMultiplier={1.3} numberOfLines={2} accessibilityLiveRegion="polite" testID="film-line">{line}</Text>
            {undoButton ??
              (shot ? (
                recapButton
              ) : waiting ? (
                <TextButton testID="film-review" title={`Call ${waiting} ${waiting === 1 ? 'shot' : 'shots'}`} onPress={() => open(nextWaiting(marks, -1)!)} />
              ) : onFind && film.rim && !film.searched ? (
                <TextButton testID="film-find" title="Find my shots" onPress={onFind} />
              ) : (
                recapButton
              ))}
          </View>
          <View style={styles.calls}>
            <CallButton call="missed" on={shot ? shot.call === 'missed' : true} selected={shot?.call === 'missed'} onPress={() => void call('missed')} />
            <CallButton call="made" on={shot ? shot.call === 'made' : true} selected={shot?.call === 'made'} onPress={() => void call('made')} />
          </View>
          {prev || next ? (
            <View style={styles.around}>
              {prev ? <Around testID="film-prev" dir={-1} n={marks.indexOf(prev) + 1} onPress={() => open(prev)} /> : <View />}
              {next ? <Around testID="film-next" dir={1} n={marks.indexOf(next) + 1} onPress={() => open(next)} /> : <View />}
            </View>
          ) : null}
        </>
      )}
    </View>
  );

  if (wide) {
    return (
      <View style={[styles.root, { flexDirection: 'row', paddingLeft: insets.left, paddingRight: insets.right }]} testID="screen-film">
        {stage}
        <View style={{ width: panelW, justifyContent: 'flex-end', paddingTop: insets.top, backgroundColor: colors.bg }}>{controls}</View>
      </View>
    );
  }
  return (
    <View style={styles.root} testID="screen-film">
      {stage}
      <View style={{ backgroundColor: colors.bg, alignItems: 'center' }}>
        <View style={{ width: panelW }}>{controls}</View>
      </View>
    </View>
  );
}

/** Every shot by number, to jump between them. */
function ShotStrip({ marks, listed, current, onOpen }: { marks: Mark[]; listed: Mark[]; current: number; onOpen: (m: Mark) => void }) {
  const ref = useRef<React.ComponentRef<typeof ScrollView>>(null);
  const at = listed.findIndex((m) => m.id === current);
  useEffect(() => {
    ref.current?.scrollTo({ x: Math.max(0, at * (CHIP + 3) - 2 * CHIP), animated: true });
  }, [at]);
  return (
    <ScrollView ref={ref} horizontal showsHorizontalScrollIndicator={false} style={{ marginTop: 14 }} contentContainerStyle={{ gap: 3, paddingHorizontal: 20 }} testID="film-strip">
      {listed.map((m) => {
        const n = marks.indexOf(m) + 1;
        return (
          <Pressable
            key={m.id}
            testID={`film-shot-${n}`}
            accessibilityRole="button"
            accessibilityState={{ selected: m.id === current }}
            accessibilityLabel={`Shot ${n}, ${m.call ? SAID[m.call].toLowerCase() : 'no call yet'}${isChanged(m) ? ', changed by you' : ''}`}
            onPress={() => onOpen(m)}
            style={[styles.chip, m.id === current && styles.chipOn]}
          >
            <Text style={styles.chipNum} allowFontScaling={false}>{n}</Text>
            <ShotMark mark={m.call ?? 'open'} size={12} />
            {isChanged(m) ? <ChangedMark /> : null}
          </Pressable>
        );
      })}
    </ScrollView>
  );
}

function Around({ testID, dir, n, onPress }: { testID: string; dir: -1 | 1; n: number; onPress: () => void }) {
  return (
    <Pressable testID={testID} accessibilityRole="button" onPress={onPress} style={({ pressed }) => [styles.aroundButton, dir === 1 && { flexDirection: 'row-reverse' }, pressed && { opacity: 0.45 }]}>
      <Ionicons name={dir === -1 ? 'play-skip-back' : 'play-skip-forward'} size={18} color={colors.text} />
      <Text style={styles.aroundText} maxFontSizeMultiplier={1.3}>Shot {n}</Text>
    </Pressable>
  );
}

function SpeedButton({ s, on, onPress }: { s: Speed; on: boolean; onPress: () => void }) {
  return (
    <Pressable testID={`film-speed-${s.label.replace('/', '-')}`} accessibilityRole="radio" accessibilityLabel={s.spoken} accessibilityState={{ checked: on }} onPress={onPress} style={[styles.speed, on && { backgroundColor: colors.text }]}>
      <Text style={[styles.speedText, on && { color: colors.bg }]} maxFontSizeMultiplier={1.2}>{s.label}</Text>
    </Pressable>
  );
}

/** Filled while it can be tapped as an answer, or when it is the call this shot has. */
function CallButton({ call, on, selected, onPress }: { call: Call; on: boolean; selected: boolean; onPress: () => void }) {
  const ink = colors.text;
  return (
    <Pressable
      testID={`film-${call}`}
      accessibilityRole="button"
      accessibilityLabel={SAID[call]}
      accessibilityState={{ selected }}
      onPress={onPress}
      style={({ pressed }) => [styles.call, selected && { borderColor: colors.text, backgroundColor: colors.surfaceAlt }, !on && !selected && { opacity: 0.6 }, pressed && { transform: [{ scale: 0.97 }] }]}
    >
      <Ionicons name={ICON[call]} size={24} color={ink} />
      <Text style={[styles.callText, { color: ink }]} maxFontSizeMultiplier={1.15}>{SAID[call]}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.film },
  head: { position: 'absolute', left: 0, right: 0, flexDirection: 'row', alignItems: 'flex-start', paddingHorizontal: 6, paddingTop: 2, paddingBottom: 8 },
  title: { fontFamily: display.num, fontSize: 40, lineHeight: 44, color: colors.text },
  of: { fontSize: 24 },
  sub: { fontFamily: text.medium, fontSize: 14, color: colors.text },
  tools: { position: 'absolute', left: 12, right: 12, bottom: 10, flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'flex-end', gap: 8 },
  transport: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingHorizontal: 20, paddingTop: 8 },
  speeds: { flex: 1, flexDirection: 'row', justifyContent: 'flex-end', gap: 2 },
  speed: { flex: 1, maxWidth: 58, minHeight: 48, borderRadius: 24, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.surfaceAlt },
  speedText: { fontFamily: text.semibold, fontSize: 15, color: colors.text },
  say: { flexDirection: 'row', alignItems: 'center', minHeight: 60, paddingLeft: 20, paddingRight: 12 },
  question: { fontFamily: display.num, fontSize: 28, lineHeight: 32, color: colors.text },
  line: { flex: 1, fontFamily: text.regular, fontSize: 16, color: colors.text },
  calls: { flexDirection: 'row', gap: 12, paddingHorizontal: 20 },
  call: { flex: 1, minHeight: 72, borderRadius: 16, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 12, backgroundColor: colors.surface, borderWidth: 1.5, borderColor: colors.outline },
  callText: { fontFamily: text.semibold, fontSize: 20 },
  around: { flexDirection: 'row', justifyContent: 'space-between', paddingHorizontal: 12, paddingTop: 4 },
  aroundButton: { minHeight: 48, paddingHorizontal: 8, flexDirection: 'row', alignItems: 'center', gap: 6 },
  aroundText: { fontFamily: text.medium, fontSize: 15, color: colors.textMuted },
  chip: { width: CHIP, height: 60, borderRadius: 10, alignItems: 'center', justifyContent: 'center', gap: 4, backgroundColor: colors.surface, borderWidth: 2, borderColor: colors.surface },
  chipOn: { backgroundColor: colors.surfaceAlt, borderColor: colors.text },
  chipNum: { fontFamily: display.num, fontSize: 20, lineHeight: 24, color: colors.text, fontVariant: ['tabular-nums'] },
});
