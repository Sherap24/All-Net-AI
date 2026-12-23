import { Ionicons } from '@expo/vector-icons';
import { useIsFocused } from 'expo-router';
import { useKeepAwake } from 'expo-keep-awake';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ActivityIndicator, AppState, BackHandler, Linking, Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import Svg, { Circle, Path, Rect } from 'react-native-svg';
import { Camera, CommonResolutions, type Recorder as VideoRecorder, useCameraDevice, useCameraPermission, useVideoOutput } from 'react-native-vision-camera';
import { clock, fit, RECORD_BITS_PER_S, recordLimit } from '../../film/model';
import { films } from '../../film/store';
import { colors, display, font, space } from '../../theme';
import { PaintNumber } from '../PaintNumber';
import { Button, ErrorBanner, Screen } from '../ui';
import { Scrim } from './parts';

/** Twice the usual rate, so half speed still shows a new picture 30 times a second. */
const FPS = 60;
/** Size of the shutter. */
const RING = 100;

type Phase = 'ready' | 'starting' | 'recording' | 'saving';

/** The camera. Films without sound, straight into the app's own storage. */
export function Recorder({ onDone, onClose }: { onDone: (id: string) => void; onClose: () => void }) {
  const { hasPermission, canRequestPermission, requestPermission } = useCameraPermission();
  const device = useCameraDevice('back');
  if (!hasPermission) {
    return (
      <Screen testID="film-permission">
        <Text style={font.h1}>Use the camera</Text>
        <Text style={[font.body, { color: colors.textMuted, lineHeight: 22, marginVertical: space.lg }]}>Airball needs the camera to film your shots. It records no sound, and the video stays on this phone.</Text>
        {canRequestPermission ? (
          <Button testID="film-allow" title="Continue" onPress={() => void requestPermission()} />
        ) : (
          <Button testID="film-allow-settings" title="Open settings" onPress={() => void Linking.openSettings()} />
        )}
        <Button testID="film-camera-close" title="Not now" variant="ghost" onPress={onClose} />
      </Screen>
    );
  }
  if (!device) {
    return (
      <Screen testID="film-no-camera">
        <Text style={font.h1}>No camera found</Text>
        <Text style={[font.body, { color: colors.textMuted, lineHeight: 22, marginVertical: space.lg }]}>Film with another camera, then choose the video from your library.</Text>
        <Button testID="film-camera-close" title="Go back" onPress={onClose} />
      </Screen>
    );
  }
  return <Viewfinder device={device} onDone={onDone} onClose={onClose} />;
}

function Viewfinder({ device, onDone, onClose }: { device: NonNullable<ReturnType<typeof useCameraDevice>>; onDone: (id: string) => void; onClose: () => void }) {
  useKeepAwake();
  const insets = useSafeAreaInsets();
  const win = useWindowDimensions();
  const focused = useIsFocused();
  const [front, setFront] = useState(AppState.currentState === 'active');
  const [phase, setPhase] = useState<Phase>('ready');
  const [live, setLive] = useState(false);
  const [fps, setFps] = useState<number | null>(null);
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [far, setFar] = useState(false);
  // Held here because the camera stops writing when this object is cleaned up.
  const recorder = useRef<VideoRecorder | null>(null);
  const mounted = useRef(true);
  const starting = useRef(false);
  /** Asked to stop while the camera was still starting, so there is nothing worth keeping. Never set later than that. */
  const quit = useRef(false);
  const [limit] = useState(() => recordLimit(films.freeBytes()));

  const output = useVideoOutput({ targetResolution: CommonResolutions.FHD_16_9, targetBitRate: RECORD_BITS_PER_S, enableAudio: false });
  const outputs = useMemo(() => [output], [output]);
  const constraints = useMemo(() => [{ fps: FPS }], []);

  const stop = useCallback(() => {
    if (starting.current) quit.current = true;
    if (!recorder.current?.isRecording) return;
    setPhase('saving');
    recorder.current.stopRecording().catch(() => {
      // Already stopping by itself: the finished callback follows.
    });
  }, []);

  useEffect(() => {
    // Leaving the app ends the recording. What was filmed so far is kept.
    const sub = AppState.addEventListener('change', (s) => {
      setFront(s === 'active');
      if (s === 'background') stop();
    });
    return () => sub.remove();
  }, [stop]);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      stop();
    };
  }, [stop]);
  useEffect(() => {
    const sub = BackHandler.addEventListener('hardwareBackPress', () => {
      if (phase === 'ready') return false;
      stop();
      return true;
    });
    return () => sub.remove();
  }, [phase, stop]);
  useEffect(() => {
    if (phase !== 'recording') return;
    const from = Date.now();
    setSeconds(0);
    const timer = setInterval(() => setSeconds((Date.now() - from) / 1000), 250);
    return () => clearInterval(timer);
  }, [phase]);

  const start = async () => {
    if (phase !== 'ready' || !limit) return;
    setPhase('starting');
    setError(null);
    quit.current = false;
    starting.current = true;
    const { id, path } = films.begin();
    const end = (problem: string | null) => {
      recorder.current = null;
      starting.current = false;
      let kept = false;
      try {
        kept = films.finish(id);
      } catch {
        // It could not even be looked at. If there is a video, the list finds it later.
      }
      if (quit.current && kept) void films.remove(id).catch(() => {});
      if (!mounted.current) return;
      setPhase('ready');
      if (quit.current) return;
      if (kept) onDone(id);
      else setError(problem ?? 'Nothing was recorded. Try again.');
    };
    try {
      recorder.current = await output.createRecorder({ filePath: path, maxDuration: limit.seconds, maxFileSize: limit.bytes });
      await recorder.current.startRecording(
        () => end(null),
        () => end('The camera stopped by itself. Try again.'),
      );
      starting.current = false;
      // The screen may have gone, or the app been left, while the camera was starting.
      if (quit.current || !mounted.current || AppState.currentState === 'background') stop();
      else setPhase('recording');
    } catch {
      end('The camera could not start. Close other camera apps and try again.');
    }
  };

  const on = phase === 'recording';
  const busy = phase === 'starting' || phase === 'saving';
  const wide = win.width > win.height;
  const wider = device.minZoom < 1;
  // The camera's preview is 4:3 and the video is 16:9 from the middle of it. Showing only that part
  // keeps a rim near the edge from looking safe while it is being cut off.
  const shown = fit(wide ? { w: 16, h: 9 } : { w: 9, h: 16 }, { w: win.width, h: win.height });
  // Against the top (or the left, sideways), so what a tall screen has left over goes to the controls.
  const place = { left: wide ? 0 : (win.width - shown.w) / 2, top: 0, width: shown.w, height: shown.h };
  // The words sit on the picture, above the shutter, and never across the picture's lower edge.
  const spare = win.height - shown.h;
  const wordsAt = Math.max(insets.bottom + 20 + RING + 14, spare + 12);
  const problem = error ?? (limit ? null : 'This phone is almost full. Free up about 1 GB to record.');

  const lens = wider ? (
    <Pressable testID="film-lens" accessibilityRole="switch" accessibilityState={{ checked: far }} accessibilityLabel="Wide view" onPress={() => setFar((v) => !v)} style={styles.lens}>
      <Text style={styles.lensText} allowFontScaling={false}>{far ? `${Math.round(device.minZoom * 10) / 10}x` : '1x'}</Text>
    </Pressable>
  ) : null;
  const shutter = (
    <Pressable
      testID={on ? 'film-stop' : 'film-start'}
      accessibilityRole="button"
      accessibilityLabel={on ? 'Stop recording' : 'Start recording'}
      disabled={!limit || !live || busy}
      onPress={on ? stop : () => void start()}
      style={({ pressed }) => [styles.shutter, (!limit || !live || pressed) && { opacity: 0.5 }]}
    >
      {/* The rim from above: orange iron, and the ball drops in to start. */}
      <Svg width={RING} height={RING} viewBox="0 0 104 104" style={StyleSheet.absoluteFill}>
        <Circle cx={52} cy={52} r={42} fill={colors.onSky} fillOpacity={0.7} stroke={colors.onSky} strokeWidth={20} />
        <Circle cx={52} cy={52} r={42} fill="none" stroke={colors.brick} strokeWidth={12} />
        {busy ? null : on ? <Rect x={37} y={37} width={30} height={30} fill={colors.text} /> : <Circle cx={52} cy={52} r={25} fill={colors.text} />}
      </Svg>
      {busy ? <ActivityIndicator color={colors.text} /> : null}
    </Pressable>
  );
  const facts = (
    <Text style={styles.facts} maxFontSizeMultiplier={1.2}>
      {fps ? `${Math.round(fps)} fps` : ''}
      {limit ? `${fps ? '\n' : ''}${Math.floor(limit.seconds / 60)} min` : ''}
    </Text>
  );

  return (
    <View style={styles.root} testID="screen-film-record">
      <Camera
        style={[{ position: 'absolute' }, place]}
        device={device}
        isActive={focused && front}
        outputs={outputs}
        constraints={constraints}
        resizeMode="cover"
        zoom={far ? device.minZoom : 1}
        onSessionConfigSelected={(c) => setFps(c.selectedFPS ?? null)}
        onStarted={() => setLive(true)}
        onStopped={() => setLive(false)}
        onError={() => setError('The camera had a problem. Go back and open it again.')}
      />
      <View style={[{ position: 'absolute' }, place]} pointerEvents="none">
        <Scrim edge="top" height={insets.top + 90} />
        <Scrim edge="bottom" height={wide ? 120 : wordsAt - spare + 130} />
        {phase === 'ready' ? <Corners width={shown.w} top={insets.top + 78} bottom={shown.h - (wide ? 104 : wordsAt - spare + 76)} /> : null}
      </View>
      <View style={[styles.top, { top: insets.top, left: insets.left + 10, width: shown.w - insets.left - 10 - 14 }]}>
        <Pressable testID="film-camera-close" accessibilityRole="button" accessibilityLabel={phase === 'ready' ? 'Close the camera' : 'Stop and save'} onPress={phase === 'ready' ? onClose : stop} style={styles.close}>
          <Ionicons name="close" size={28} color={colors.text} />
        </Pressable>
        <PaintNumber testID="film-clock" accessibilityLabel={on ? `Recording, ${clock(seconds)}` : 'Not recording'} style={{ fontSize: 60, lineHeight: 72, paddingHorizontal: 10, backgroundColor: 'rgba(10,19,48,0.6)', color: on ? colors.accent : colors.text }}>
          {clock(on ? seconds : 0)}
        </PaintNumber>
      </View>
      <View style={wide ? [styles.under, { left: insets.left + 20, width: shown.w - insets.left - 40, bottom: insets.bottom + 12 }] : [styles.under, { left: 20, right: 20, bottom: wordsAt }]} pointerEvents="none">
        <ErrorBanner message={problem} testID="film-camera-error" />
        {problem ? null : (
          <>
            <Text style={[styles.say, win.width < 380 && { fontSize: 23, lineHeight: 27 }]} maxFontSizeMultiplier={1.1}>{on ? 'Go shoot' : phase === 'saving' ? 'Saving your video' : 'You and the rim, both in frame'}</Text>
            <Text style={styles.tip} maxFontSizeMultiplier={1.3}>{on ? 'Tap the ring when you are done.' : phase === 'saving' ? 'Keep the app open.' : 'Lean the phone on a bag. No sound is recorded.'}</Text>
          </>
        )}
      </View>
      {wide ? (
        <View style={[styles.sideBar, { right: insets.right, width: Math.max(RING + 24, win.width - shown.w - insets.right), paddingTop: insets.top + 12, paddingBottom: insets.bottom + 12 }]} pointerEvents="box-none">
          <View style={{ minHeight: 56 }}>{lens}</View>
          {shutter}
          <View style={{ minHeight: 56, justifyContent: 'flex-end' }}>{facts}</View>
        </View>
      ) : (
        <View style={[styles.row, { bottom: insets.bottom + 20 }]} pointerEvents="box-none">
          <View style={styles.slot}>{lens}</View>
          {shutter}
          <View style={styles.slot}>{facts}</View>
        </View>
      )}
    </View>
  );
}

/** Four corners inside the picture: keep the player and the rim between them. */
function Corners({ width, top, bottom }: { width: number; top: number; bottom: number }) {
  const [l, r, k] = [18, width - 18, 30];
  if (bottom - top < 3 * k) return null;
  return (
    <Svg style={StyleSheet.absoluteFill} width="100%" height="100%">
      <Path d={`M${l} ${top + k}V${top}H${l + k}M${r - k} ${top}H${r}V${top + k}M${r} ${bottom - k}V${bottom}H${r - k}M${l + k} ${bottom}H${l}V${bottom - k}`} fill="none" stroke={colors.text} strokeWidth={4} />
    </Svg>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.bg },
  top: { position: 'absolute', flexDirection: 'row', alignItems: 'flex-start', justifyContent: 'space-between' },
  /** Dark ground here and behind the clock: outdoors the picture is often white. */
  close: { width: 48, height: 48, marginTop: 6, borderRadius: 24, backgroundColor: 'rgba(10,19,48,0.6)', alignItems: 'center', justifyContent: 'center' },
  under: { position: 'absolute', alignItems: 'center' },
  say: { fontFamily: display.heavy, fontSize: 26, lineHeight: 30, color: colors.text, textTransform: 'uppercase', textAlign: 'center', textShadowColor: colors.film, textShadowRadius: 6 },
  tip: { color: colors.text, fontSize: 14, lineHeight: 20, textShadowColor: colors.film, textShadowRadius: 6, marginTop: 2, textAlign: 'center' },
  row: { position: 'absolute', left: 28, right: 28, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  sideBar: { position: 'absolute', top: 0, bottom: 0, alignItems: 'center', justifyContent: 'space-between' },
  slot: { width: 60, alignItems: 'center' },
  lens: { width: 56, height: 56, borderRadius: 28, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.surfaceAlt },
  lensText: { color: colors.text, fontWeight: '700', fontSize: 16 },
  shutter: { width: RING, height: RING, alignItems: 'center', justifyContent: 'center' },
  facts: { color: colors.text, fontSize: 13, lineHeight: 18, fontWeight: '600', textAlign: 'center' },
});
