import { Ionicons } from '@expo/vector-icons';
import { router, useLocalSearchParams } from 'expo-router';
import React, { useState } from 'react';
import { Text, View } from 'react-native';
import { api, track } from '../../../src/api/client';
import { resolveMediaUrl } from '../../../src/api/config';
import type { HoopBox, Preview, SessionStatus } from '../../../src/api/types';
import { HoopEditor } from '../../../src/components/HoopEditor';
import { Button, Card, ErrorBanner, Loading, ProgressBar, Screen } from '../../../src/components/ui';
import { usePolling } from '../../../src/lib/usePolling';
import { colors, font, space } from '../../../src/theme';

export default function HoopConfirm() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const [status, setStatus] = useState<SessionStatus | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [box, setBox] = useState<HoopBox | null>(null);
  const [edited, setEdited] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState<'confirm' | 'skip' | null>(null);

  usePolling(async () => {
    if (!id || preview) return true;
    const s = await api.session(id);
    setStatus(s.status);
    if (s.status === 'failed') {
      setFailure(s.error || 'We could not read this video.');
      return true;
    }
    if (s.status === 'queued' || s.status === 'processing') {
      router.replace(`/session/${id}/processing`);
      return true;
    }
    if (s.status === 'done') {
      router.replace(`/session/${id}`);
      return true;
    }
    if (s.status === 'preview_ready') {
      const p = await api.preview(id);
      setPreview(p);
      setBox(p.proposed_hoop);
      return true;
    }
    return false;
  }, 2500);

  const analyze = async (hoop: HoopBox | null) => {
    if (!id) return;
    setBusy(hoop ? 'confirm' : 'skip');
    setError(null);
    try {
      await api.analyze(id, hoop);
      track(hoop ? 'preview_confirmed' : 'preview_skipped', { session_id: id, edited: hoop ? edited : undefined, had_proposal: !!preview?.proposed_hoop });
      router.replace(`/session/${id}/processing`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  if (failure) {
    return (
      <Screen testID="screen-hoop" edges={[]}>
        <Card>
          <Text style={[font.h2, { color: colors.missed }]}>Upload couldn't be processed</Text>
          <Text style={[font.body, { color: colors.textMuted, marginTop: space.sm }]}>{failure}</Text>
          <Button testID="hoop-back-home" title="Back to sessions" variant="secondary" onPress={() => router.replace('/')} style={{ marginTop: space.lg }} />
        </Card>
      </Screen>
    );
  }

  if (!preview) {
    return (
      <Screen testID="screen-hoop" edges={[]}>
        <Card testID="hoop-waiting">
          <Text style={font.h2}>Preparing a preview…</Text>
          <Text style={[font.small, { marginTop: space.xs, marginBottom: space.lg }]}>
            We're grabbing a frame from your video and looking for the rim. This usually takes a few seconds.
          </Text>
          <ProgressBar value={status === 'uploaded' ? 0.5 : 0.15} />
        </Card>
        <Loading label="Waiting for the preview" />
      </Screen>
    );
  }

  const frameUrl = resolveMediaUrl(preview.frame_url) || '';
  return (
    <Screen testID="screen-hoop" edges={[]}>
      <Text style={font.h1} testID="hoop-title">{box ? 'Is this the rim?' : 'Where is the rim?'}</Text>
      <Text style={[font.small, { marginTop: space.xs, marginBottom: space.lg }]}>
        We judge made vs. missed by watching the ball pass through this box, so it has to be on the rim.
      </Text>
      <ErrorBanner message={error} testID="hoop-error" />
      <HoopEditor
        frameUrl={frameUrl}
        frameW={preview.frame_w}
        frameH={preview.frame_h}
        box={box}
        onChange={(b) => {
          setBox(b);
          setEdited(true);
        }}
      />
      <View style={{ flexDirection: 'row', gap: space.sm, alignItems: 'center', marginTop: space.md }}>
        <Ionicons name="hand-left-outline" size={16} color={colors.textMuted} />
        <Text style={[font.small, { flex: 1 }]}>
          {box ? 'Wrong spot? Drag on the image to draw a new box around the rim.' : "We couldn't find the rim. Drag on the image to draw a box around it."}
        </Text>
      </View>
      {preview.proposal_reason && !edited ? (
        <Text style={[font.tiny, { marginTop: space.xs }]} testID="hoop-reason">{preview.proposal_reason}</Text>
      ) : null}
      {edited && preview.proposed_hoop ? (
        <Button testID="hoop-reset" title="Reset to suggested box" variant="ghost" small icon="refresh" onPress={() => { setBox(preview.proposed_hoop); setEdited(false); }} style={{ alignSelf: 'flex-start', marginTop: space.xs }} />
      ) : null}

      <View style={{ gap: space.md, marginTop: space.xl }}>
        <Button
          testID="hoop-confirm"
          title={edited || !preview.proposed_hoop ? 'Use my box' : 'Looks right'}
          icon="checkmark"
          onPress={() => box && analyze(box)}
          disabled={!box || !!busy}
          loading={busy === 'confirm'}
        />
        <Button
          testID="hoop-skip"
          title="Skip (all shots will stay uncertain)"
          variant="secondary"
          onPress={() => analyze(null)}
          disabled={!!busy}
          loading={busy === 'skip'}
        />
      </View>
    </Screen>
  );
}
