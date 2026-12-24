import { Ionicons } from '@expo/vector-icons';
import { router, useFocusEffect, useNavigation } from 'expo-router';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, AppState, BackHandler, Linking, Platform, Text, View } from 'react-native';
import { ApiError, api, getAuthToken, track } from '../../src/api/client';
import { hostOf } from '../../src/api/serverUrl';
import type { CameraPosition, Orientation, PickedVideo } from '../../src/api/types';
import { UPLOAD_CANCELLED, uploadSession, UploadHandle } from '../../src/api/upload';
import { useAuth } from '../../src/auth/AuthContext';
import { fmtSize, isLarge, uploadProblem } from '../../src/components/capture/uploadRules';
import { useServer } from '../../src/components/capture/useServer';
import { FilmHome } from '../../src/components/film/FilmHome';
import { Segmented } from '../../src/components/Segmented';
import { SetupTips } from '../../src/components/SetupTips';
import { Button, Card, ErrorBanner, Field, ProgressBar, Screen } from '../../src/components/ui';
import { confirmAsync } from '../../src/lib/dialogs';
import { discardCopy } from '../../src/lib/discardCopy';
import { fmtDuration } from '../../src/lib/format';
import { CaptureError, pickFromLibrary, recordVideo, recoverPendingVideo, takeRecoveredVideo } from '../../src/lib/pickVideo';
import { colors, font, space } from '../../src/theme';

const CAMERA: Array<{ value: CameraPosition; label: string }> = [
  { value: 'side', label: 'Side' },
  { value: 'behind', label: 'Behind' },
  { value: 'baseline', label: 'Baseline' },
  { value: 'front', label: 'Front' },
  { value: 'other', label: 'Other' },
];
const ORIENT: Array<{ value: Orientation; label: string }> = [
  { value: 'landscape', label: 'Landscape' },
  { value: 'portrait', label: 'Portrait' },
];

type Phase = 'idle' | 'checking' | 'sending' | 'finishing';

export default function NewSession() {
  const { user } = useAuth();
  const server = useServer();
  const navigation = useNavigation();
  const [video, setVideo] = useState<PickedVideo | null>(null);
  const [title, setTitle] = useState('');
  const [camera, setCamera] = useState<CameraPosition | null>(null);
  const [orientation, setOrientation] = useState<Orientation | null>(null);
  const [notes, setNotes] = useState('');
  const [phase, setPhase] = useState<Phase>('idle');
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [needsSettings, setNeedsSettings] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  /** An upload tried and did not finish; the video is still chosen. */
  const [retry, setRetry] = useState(false);
  /** Finished while the player was on another tab. */
  const [finishedId, setFinishedId] = useState<string | null>(null);
  const handle = useRef<UploadHandle | null>(null);
  const picking = useRef(false);
  // Attempts are numbered. Cancelling clears `active`, so whatever that attempt was waiting for is
  // ignored. A ref, not state: a second tap can arrive before the first one has re-rendered.
  const attempts = useRef(0);
  const active = useRef(0);
  const mounted = useRef(true);

  const uploading = phase !== 'idle';

  const choose = useCallback((v: PickedVideo) => {
    setVideo(v);
    setError(null);
    setNeedsSettings(false);
    setRetry(false);
    setFinishedId(null);
  }, []);

  const pick = async (fn: () => Promise<PickedVideo | null>) => {
    if (picking.current) return;
    picking.current = true;
    setError(null);
    setNeedsSettings(false);
    setNotice(null);
    try {
      const v = await fn();
      if (v) choose(v); // null: closed the picker, nothing to say
    } catch (e) {
      setError((e as Error).message);
      setNeedsSettings(e instanceof CaptureError && e.openSettings);
    } finally {
      picking.current = false;
    }
  };

  // Android may close the app while the camera is open; pick up the video it left behind.
  useEffect(() => {
    if (Platform.OS !== 'android') return;
    const recover = async () => {
      if (active.current) return;
      await recoverPendingVideo();
      const v = takeRecoveredVideo();
      if (!v || !mounted.current) return;
      picking.current = false;
      choose(v);
      setNotice('Android closed the app for a moment. Your video is safe.');
    };
    void recover();
    const offFocus = navigation.addListener('focus', () => void recover());
    const sub = AppState.addEventListener('change', (s) => {
      if (s === 'active') void recover();
    });
    return () => {
      offFocus();
      sub.remove();
    };
  }, [choose, navigation]);

  // Signing out or switching server removes this screen: the upload must not carry on.
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      active.current = 0;
      handle.current?.abort();
    };
  }, []);

  const stop = useCallback(async () => {
    const ok = await confirmAsync('Stop the upload?', 'Your video stays chosen, but the upload starts over next time.', 'Stop upload', true);
    if (!ok || !active.current) return; // finished while the question was open
    active.current = 0;
    handle.current?.abort();
    handle.current = null;
    setPhase('idle');
    setRetry(true);
  }, []);

  // Back would leave the app, which can end the upload.
  useFocusEffect(
    useCallback(() => {
      if (!uploading || Platform.OS === 'web') return;
      const sub = BackHandler.addEventListener('hardwareBackPress', () => {
        void stop();
        return true;
      });
      return () => sub.remove();
    }, [uploading, stop]),
  );
  useEffect(() => {
    if (!uploading || Platform.OS !== 'web') return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [uploading]);

  const reset = () => {
    setVideo(null);
    setTitle('');
    setNotes('');
    setCamera(null);
    setOrientation(null);
    setRetry(false);
    setNotice(null);
  };

  const upload = async () => {
    if (!video || active.current) return;
    const mine = ++attempts.current;
    active.current = mine;
    const live = () => active.current === mine;
    const token = getAuthToken();
    setError(null);
    setNotice(null);
    setProgress(0);
    try {
      if (isLarge(video.size)) {
        const ok = await confirmAsync(
          `Upload ${fmtSize(video.size)}?`,
          'This can take a while and use a lot of mobile data. Wi-Fi is best.',
          'Upload',
        );
        if (!ok || !live()) return;
      }
      setPhase('checking');
      try {
        // Quotas and a full queue are checked before sending a large file.
        const problem = uploadProblem(video, await api.uploadCheck());
        if (problem) throw new ApiError(413, problem);
      } catch (e) {
        // Older servers have no upload-check route (404): just try the upload.
        if (!(e instanceof ApiError && e.status === 404)) throw e;
      }
      // Never send the video under another account than the one that asked.
      if (!live() || getAuthToken() !== token) return;

      track('upload_started', { size: video.size ?? null, type: video.type, platform: Platform.OS });
      const started = Date.now();
      setPhase('sending');
      handle.current = uploadSession(
        video,
        {
          title: title.trim() || undefined,
          camera_position: camera ?? undefined,
          orientation: orientation ?? undefined,
          notes: notes.trim() || undefined,
        },
        (f) => {
          if (!live()) return;
          setProgress(f);
          if (f >= 1) setPhase('finishing');
        },
      );
      const s = await handle.current.promise;
      track('upload_finished', { session_id: s.id, ms: Date.now() - started });
      if (!live()) return;
      discardCopy(video.uri);
      reset();
      if (navigation.isFocused()) router.push(`/session/${s.id}/hoop`);
      else setFinishedId(s.id);
    } catch (e) {
      if (!live() || (e instanceof ApiError && e.code === UPLOAD_CANCELLED)) return;
      setError((e as Error).message);
      // Sending a video the server refuses once more would not help.
      setRetry(!(e instanceof ApiError && (e.status === 413 || e.status === 422)));
    } finally {
      if (live()) {
        active.current = 0;
        handle.current = null;
        setPhase('idle');
      }
    }
  };

  if (server.origin === null) {
    return (
      <View testID="screen-new" style={{ flex: 1 }}>
        <FilmHome />
      </View>
    );
  }

  const problem = error ? (
    <View>
      <ErrorBanner message={error} testID="new-error" />
      {needsSettings ? (
        <Button
          testID="new-open-settings"
          title="Open settings"
          variant="secondary"
          onPress={() => void Linking.openSettings()}
          style={{ marginBottom: space.lg }}
        />
      ) : null}
    </View>
  ) : null;
  const where = server.source === 'saved' ? hostOf(server.origin) : 'our server';
  const kept = !user
    ? ''
    : user.consent_training
      ? ' You chose to help train the model, so the video is kept for that.'
      : ' Your upload is deleted after analysis. A marked-up copy and short shot clips stay until you delete the session.';

  return (
    <Screen testID="screen-new">
      <Text style={font.h1}>New session</Text>

      {!video ? (
        <View style={{ marginTop: space.lg }}>
          {finishedId ? (
            <Card testID="new-finished" style={{ marginBottom: space.lg }}>
              <Text style={font.h3}>Your video is uploaded</Text>
              <Text style={[font.small, { marginTop: space.xs, marginBottom: space.md }]}>Show us the rim to start the analysis.</Text>
              <Button
                testID="new-continue"
                title="Find the rim"
                onPress={() => {
                  router.push(`/session/${finishedId}/hoop`);
                  setFinishedId(null);
                }}
              />
            </Card>
          ) : null}
          <SetupTips />
          <View style={{ gap: space.md, marginTop: space.xl }}>
            {problem}
            <Button testID="new-record" title="Record video" icon="videocam" onPress={() => pick(recordVideo)} />
            <Button testID="new-pick" title="Choose from library" icon="images" variant="secondary" onPress={() => pick(pickFromLibrary)} />
          </View>
          <Text style={[font.small, { marginTop: space.md, textAlign: 'center' }]}>
            Up to 10 minutes. 1080p at 30 frames a second is plenty.
          </Text>
          <Button testID="new-on-phone" title="Film for slow motion, no upload" variant="ghost" onPress={() => router.navigate('/film')} style={{ marginTop: space.sm }} />
        </View>
      ) : (
        <View style={{ marginTop: space.lg }}>
          {notice ? (
            <Text testID="new-notice" accessibilityLiveRegion="polite" style={[font.body, { color: colors.textMuted, marginBottom: space.md }]}>
              {notice}
            </Text>
          ) : null}
          <Card testID="new-selected" style={{ marginBottom: space.lg }}>
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.md }}>
              <Ionicons name="film-outline" size={28} color={colors.text} />
              <View style={{ flex: 1 }}>
                <Text style={font.h3} numberOfLines={1}>{video.name}</Text>
                <Text style={font.small}>
                  {[fmtSize(video.size), video.durationMs ? fmtDuration(video.durationMs / 1000) : ''].filter(Boolean).join(' · ') || 'Video selected'}
                </Text>
              </View>
              {!uploading ? (
                <Button
                  testID="new-change"
                  title="Change"
                  accessibilityLabel="Change video"
                  variant="ghost"
                  small
                  style={{ minHeight: 48 }}
                  onPress={() => {
                    discardCopy(video.uri);
                    setVideo(null);
                    setError(null);
                    setNotice(null);
                    setRetry(false);
                  }}
                />
              ) : null}
            </View>
            {isLarge(video.size) && !uploading ? (
              <Text testID="new-large" style={[font.small, { color: colors.warn, marginTop: space.sm }]}>
                This is a big file. Upload it on Wi-Fi.
              </Text>
            ) : null}
          </Card>

          {uploading ? (
            <Card testID="new-progress">
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.md, marginBottom: space.sm }} accessibilityLiveRegion="polite">
                {phase !== 'sending' ? <ActivityIndicator color={colors.textMuted} /> : null}
                <Text style={font.h2} testID="new-phase">
                  {phase === 'checking' ? 'Checking with the server' : phase === 'sending' ? `Uploading ${Math.floor(progress * 100)}%` : 'Finishing upload'}
                </Text>
              </View>
              <ProgressBar value={progress} testID="new-progress-bar" />
              <Text style={[font.small, { marginTop: space.sm }]}>
                {phase === 'finishing' ? 'Everything is sent. The server is checking the video.' : 'Keep the app open until this finishes. You can use the other tabs.'}
              </Text>
              <Button testID="new-cancel" title="Cancel upload" variant="ghost" small onPress={() => void stop()} style={{ marginTop: space.sm, minHeight: 48 }} />
            </Card>
          ) : (
            <>
              <Field label="Title (optional)" testID="new-title" value={title} onChangeText={setTitle} maxLength={120} placeholder="Tuesday shootaround" />
              <Segmented label="Where the camera was (optional)" testID="new-camera" options={CAMERA} value={camera} onChange={setCamera} />
              <Segmented label="Orientation (optional)" testID="new-orientation" options={ORIENT} value={orientation} onChange={setOrientation} />
              <Field label="Notes (optional)" testID="new-notes" value={notes} onChangeText={setNotes} maxLength={500} multiline placeholder="Spot, drill, how you felt" />
              {problem}
              <Button testID="new-upload" title={retry ? 'Try again' : 'Upload and analyze'} icon="cloud-upload" onPress={upload} />
              <Text style={[font.small, { marginTop: space.md }]} testID="new-privacy">
                Your video goes to {where} for analysis.{kept}
              </Text>
            </>
          )}
        </View>
      )}
    </Screen>
  );
}
