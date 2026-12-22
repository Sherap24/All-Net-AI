import { Ionicons } from '@expo/vector-icons';
import { useIsFocused } from 'expo-router';
import { useKeepAwake } from 'expo-keep-awake';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ActivityIndicator, AppState, BackHandler, Linking, Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Camera, CommonResolutions, type Recorder as VideoRecorder, useCameraDevice, useCameraPermission, useVideoOutput } from 'react-native-vision-camera';
import { clock, fit, RECORD_BITS_PER_S, recordLimit } from '../../film/model';
import { films } from '../../film/store';
import { colors, font, space } from '../../theme';
import { Button, ErrorBanner, Screen } from '../ui';

/** Twice the usual rate, so half speed still shows a new picture 30 times a second. */
const FPS = 60;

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
  const [limit] = useState(() => recordLimit(films.freeBytes()));

  const output = useVideoOutput({ targetResolution: CommonResolutions.FHD_16_9, targetBitRate: RECORD_BITS_PER_S, enableAudio: false });
  const outputs = useMemo(() => [output], [output]);
  const constraints = useMemo(() => [{ fps: FPS }], []);

  const stop = useCallback(() => {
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
    const { id, path } = films.begin();
    const end = (problem: string | null) => {
      recorder.current = null;
      let kept = false;
      try {
        kept = films.finish(id);
      } catch {
        // The video is there without its details; the list still finds it.
      }
      if (!mounted.current) return;
      setPhase('ready');
      if (kept) onDone(id);
      else setError(problem ?? 'Nothing was recorded. Try again.');
    };
    try {
      recorder.current = await output.createRecorder({ filePath: path, maxDuration: limit.seconds, maxFileSize: limit.bytes });
      await recorder.current.startRecording(
        () => end(null),
        () => end('The camera stopped by itself. Try again.'),
      );
      // The screen may have gone, or the app been left, while the camera was starting.
      if (!mounted.current || AppState.currentState === 'background') stop();
      else setPhase('recording');
    } catch {
      end('The camera could not start. Close other camera apps and try again.');
    }
  };

  const on = phase === 'recording';
  const wide = win.width > win.height;
  const wider = device.minZoom < 1;
  // The camera's preview is 4:3 and the video is 16:9 from the middle of it. Showing only that part
  // keeps a rim near the edge from looking safe while it is being cut off.
  const shown = fit(wide ? { w: 16, h: 9 } : { w: 9, h: 16 }, { w: win.width, h: win.height });
  return (
    <View style={styles.root} testID="screen-film-record">
      <Camera
        style={{ position: 'absolute', left: (win.width - shown.w) / 2, top: (win.height - shown.h) / 2, width: shown.w, height: shown.h }}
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
      <View style={[styles.top, { paddingTop: insets.top + 4, paddingLeft: insets.left + 8, paddingRight: insets.right + 16 }]}>
        <Pressable testID="film-camera-close" accessibilityRole="button" accessibilityLabel={phase === 'ready' ? 'Close the camera' : 'Stop and save'} onPress={phase === 'ready' ? onClose : stop} style={styles.close}>
          <Ionicons name="close" size={28} color="white" />
        </Pressable>
        <Text style={styles.time} maxFontSizeMultiplier={1.3} testID="film-clock" accessibilityLabel={on ? `Recording, ${clock(seconds)}` : undefined}>
          {on ? clock(seconds) : fps ? `${Math.round(fps)} frames a second` : ''}
        </Text>
      </View>
      <View style={[styles.bottom, wide && styles.side, { paddingBottom: insets.bottom + 16, paddingRight: wide ? insets.right + 16 : 20 }]} pointerEvents="box-none">
        <ErrorBanner message={error ?? (limit ? null : 'This phone is almost full. Free up about 1 GB to record.')} testID="film-camera-error" />
        {phase === 'ready' && !error && limit ? (
          <Text style={styles.tip} maxFontSizeMultiplier={1.3}>
            Prop the phone up with you and the rim in the picture. Room for {Math.floor(limit.seconds / 60)} min.
          </Text>
        ) : null}
        <View style={styles.row}>
          <View style={styles.sideSlot}>
            {wider ? (
              <Pressable testID="film-lens" accessibilityRole="switch" accessibilityState={{ checked: far }} accessibilityLabel="Wide view" onPress={() => setFar((v) => !v)} style={styles.lens}>
                <Text style={styles.lensText} allowFontScaling={false}>{far ? `${Math.round(device.minZoom * 10) / 10}x` : '1x'}</Text>
              </Pressable>
            ) : null}
          </View>
          <Pressable
            testID={on ? 'film-stop' : 'film-start'}
            accessibilityRole="button"
            accessibilityLabel={on ? 'Stop recording' : 'Start recording'}
            disabled={!limit || !live || phase === 'starting' || phase === 'saving'}
            onPress={on ? stop : () => void start()}
            style={[styles.shutter, (!limit || !live) && { opacity: 0.4 }]}
          >
            {phase === 'starting' || phase === 'saving' ? <ActivityIndicator color="white" /> : <View style={on ? styles.square : styles.dot} />}
          </Pressable>
          <View style={styles.sideSlot} />
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: 'black' },
  top: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  close: { width: 48, height: 48, alignItems: 'center', justifyContent: 'center' },
  time: { color: 'white', fontSize: 17, fontWeight: '700', fontVariant: ['tabular-nums'], textShadowColor: 'black', textShadowRadius: 6 },
  bottom: { position: 'absolute', left: 0, right: 0, bottom: 0, paddingLeft: 20, gap: 14 },
  side: { left: undefined, width: 300 },
  tip: { color: 'white', fontSize: 15, lineHeight: 21, textAlign: 'center', textShadowColor: 'black', textShadowRadius: 6 },
  row: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  sideSlot: { width: 56, alignItems: 'center' },
  lens: { width: 48, height: 48, borderRadius: 24, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.surfaceAlt },
  lensText: { color: colors.text, fontWeight: '700', fontSize: 15 },
  shutter: { width: 76, height: 76, borderRadius: 38, borderWidth: 4, borderColor: 'white', alignItems: 'center', justifyContent: 'center' },
  dot: { width: 58, height: 58, borderRadius: 29, backgroundColor: colors.missed },
  square: { width: 30, height: 30, borderRadius: 4, backgroundColor: colors.missed },
});
