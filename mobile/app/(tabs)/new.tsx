import { Ionicons } from '@expo/vector-icons';
import { router } from 'expo-router';
import React, { useRef, useState } from 'react';
import { Platform, Text, View } from 'react-native';
import { ApiError, api, track } from '../../src/api/client';
import type { CameraPosition, Orientation, PickedVideo } from '../../src/api/types';
import { uploadSession, UploadHandle } from '../../src/api/upload';
import { Segmented } from '../../src/components/Segmented';
import { SetupTips } from '../../src/components/SetupTips';
import { Button, Card, ErrorBanner, Field, ProgressBar, Screen } from '../../src/components/ui';
import { fmtDuration } from '../../src/lib/format';
import { pickFromLibrary, recordVideo } from '../../src/lib/pickVideo';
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

function fmtSize(b: number | null | undefined) {
  if (!b) return '';
  return b > 1e9 ? `${(b / 1e9).toFixed(1)} GB` : `${(b / 1e6).toFixed(1)} MB`;
}

export default function NewSession() {
  const [video, setVideo] = useState<PickedVideo | null>(null);
  const [title, setTitle] = useState('');
  const [camera, setCamera] = useState<CameraPosition | null>(null);
  const [orientation, setOrientation] = useState<Orientation | null>(null);
  const [notes, setNotes] = useState('');
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const handle = useRef<UploadHandle | null>(null);

  const pick = async (fn: () => Promise<PickedVideo | null>) => {
    setError(null);
    try {
      const v = await fn();
      if (v) setVideo(v);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const reset = () => {
    setVideo(null);
    setTitle('');
    setNotes('');
    setCamera(null);
    setOrientation(null);
    setProgress(null);
  };

  const upload = async () => {
    if (!video) return;
    setError(null);
    setProgress(0);
    try {
      // Quotas and a full queue are checked before sending a large file.
      await api.uploadCheck();
    } catch (e) {
      // Older servers have no upload-check route (404): just try the upload.
      if (!(e instanceof ApiError && e.status === 404)) {
        setError((e as Error).message);
        setProgress(null);
        return;
      }
    }
    track('upload_started', { size: video.size ?? null, type: video.type, platform: Platform.OS });
    const started = Date.now();
    handle.current = uploadSession(
      video,
      {
        title: title.trim() || undefined,
        camera_position: camera ?? undefined,
        orientation: orientation ?? undefined,
        notes: notes.trim() || undefined,
      },
      setProgress,
    );
    try {
      const s = await handle.current.promise;
      track('upload_finished', { session_id: s.id, ms: Date.now() - started });
      reset();
      router.push(`/session/${s.id}/hoop`);
    } catch (e) {
      setError((e as Error).message);
      setProgress(null);
    } finally {
      handle.current = null;
    }
  };

  const uploading = progress !== null;

  return (
    <Screen testID="screen-new">
      <Text style={font.h1}>New session</Text>
      <Text style={[font.small, { marginTop: space.xs, marginBottom: space.lg }]}>
        Film a session, then upload it for shot-by-shot analysis.
      </Text>
      <ErrorBanner message={error} testID="new-error" />

      {!video ? (
        <>
          <SetupTips />
          <View style={{ gap: space.md, marginTop: space.lg }}>
            <Button testID="new-record" title="Record video" icon="videocam" onPress={() => pick(recordVideo)} />
            <Button testID="new-pick" title="Choose from library" icon="images" variant="secondary" onPress={() => pick(pickFromLibrary)} />
          </View>
        </>
      ) : (
        <>
          <Card testID="new-selected" style={{ marginBottom: space.lg }}>
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.md }}>
              <Ionicons name="film" size={28} color={colors.accent} />
              <View style={{ flex: 1 }}>
                <Text style={font.h3} numberOfLines={1}>{video.name}</Text>
                <Text style={font.small}>
                  {[fmtSize(video.size), video.durationMs ? fmtDuration(video.durationMs / 1000) : ''].filter(Boolean).join(' · ') || 'Video selected'}
                </Text>
              </View>
              {!uploading ? (
                <Button testID="new-change" title="Change" variant="ghost" small onPress={() => setVideo(null)} />
              ) : null}
            </View>
          </Card>

          <Field label="Title (optional)" testID="new-title" value={title} onChangeText={setTitle} maxLength={120} placeholder="e.g. Tuesday shootaround" editable={!uploading} />
          <Segmented label="Camera position (optional)" testID="new-camera" options={CAMERA} value={camera} onChange={setCamera} />
          <Segmented label="Orientation (optional)" testID="new-orientation" options={ORIENT} value={orientation} onChange={setOrientation} />
          <Field label="Notes (optional)" testID="new-notes" value={notes} onChangeText={setNotes} maxLength={500} multiline placeholder="Spot, drill, how you felt…" editable={!uploading} />

          {uploading ? (
            <Card testID="new-progress">
              <Text style={[font.h3, { marginBottom: space.sm }]}>
                Uploading… {Math.round((progress ?? 0) * 100)}%
              </Text>
              <ProgressBar value={progress ?? 0} testID="new-progress-bar" />
              <Text style={[font.small, { marginTop: space.sm }]}>Keep the app open until the upload finishes.</Text>
              <Button testID="new-cancel" title="Cancel upload" variant="ghost" small onPress={() => handle.current?.abort()} style={{ marginTop: space.sm }} />
            </Card>
          ) : (
            <Button testID="new-upload" title="Upload and analyze" icon="cloud-upload" onPress={upload} />
          )}
        </>
      )}
    </Screen>
  );
}
