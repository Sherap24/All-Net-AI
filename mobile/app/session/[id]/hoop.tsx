import { router, useNavigation, useLocalSearchParams } from 'expo-router';
import React, { useState } from 'react';
import { Text, View } from 'react-native';
import { ApiError, api, track } from '../../../src/api/client';
import { resolveMediaUrl } from '../../../src/api/config';
import type { HoopBox, Preview } from '../../../src/api/types';
import { Offline } from '../../../src/components/capture/Offline';
import { RimGuide } from '../../../src/components/capture/RimGuide';
import { HoopEditor } from '../../../src/components/HoopEditor';
import { Button, Card, ErrorBanner, Loading, Screen } from '../../../src/components/ui';
import { usePolling } from '../../../src/lib/usePolling';
import { colors, font, space } from '../../../src/theme';

export default function HoopConfirm() {
  const navigation = useNavigation();
  const { id } = useLocalSearchParams<{ id: string }>();
  const [preview, setPreview] = useState<Preview | null>(null);
  const [box, setBox] = useState<HoopBox | null>(null);
  const [draft, setDraft] = useState<HoopBox | null>(null);
  const [edited, setEdited] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [offlineMs, setOfflineMs] = useState<number | null>(null);
  const [frameFailed, setFrameFailed] = useState(false);
  const [busy, setBusy] = useState<'confirm' | 'skip' | null>(null);

  const pollNow = usePolling(
    async (isActive) => {
      if (!id || preview) return true;
      let s;
      try {
        s = await api.session(id);
      } catch (e) {
        if (!(e instanceof ApiError && e.status === 404)) throw e;
        setFailure('This session is no longer on the server.');
        return true;
      }
      if (!isActive()) return false;
      setOfflineMs(null);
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
    },
    2500,
    (_e, ms) => setOfflineMs(ms),
  );

  /** The picture's address expires after a while; ask for a new one. */
  const reloadFrame = async () => {
    if (!id) return;
    setError(null);
    try {
      setPreview(await api.preview(id));
      setFrameFailed(false);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const analyze = async (hoop: HoopBox | null) => {
    if (!id || busy) return;
    setBusy(hoop ? 'confirm' : 'skip');
    setError(null);
    try {
      await api.analyze(id, hoop);
      track(hoop ? 'preview_confirmed' : 'preview_skipped', { session_id: id, edited: hoop ? edited : undefined, had_proposal: !!preview?.proposed_hoop });
      if (navigation.isFocused()) router.replace(`/session/${id}/processing`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  if (failure) {
    return (
      <Screen testID="screen-hoop" edges={[]}>
        <Card testID="hoop-failed">
          <Text style={font.h2}>This video can't be analyzed</Text>
          <Text style={[font.body, { color: colors.textMuted, marginTop: space.sm }]}>{failure}</Text>
        </Card>
        <Button testID="hoop-record-again" title="Film another" onPress={() => router.dismissTo('/new')} style={{ marginTop: space.xl }} />
        <Button testID="hoop-back-home" title="Back to sessions" variant="secondary" onPress={() => router.dismissTo('/')} style={{ marginTop: space.md }} />
      </Screen>
    );
  }

  if (!preview) {
    return (
      <Screen testID="screen-hoop" edges={[]}>
        <View testID="hoop-waiting">
          <Text style={font.h1}>Finding the rim</Text>
          <Text style={[font.body, { color: colors.textMuted, marginTop: space.sm }]}>
            We're taking a frame from your video. It usually takes a few seconds.
          </Text>
        </View>
        {offlineMs === null ? <Loading label="Waiting for the frame" /> : <Offline retryMs={offlineMs} onRetry={pollNow} note="Your video is uploaded." />}
      </Screen>
    );
  }

  const frameUrl = resolveMediaUrl(preview.frame_url);
  const noFrame = frameFailed || !frameUrl;
  const proposed = preview.proposed_hoop;
  return (
    <Screen testID="screen-hoop" edges={[]}>
      <Text style={font.h1} testID="hoop-title">{box ? 'Is this the rim?' : 'Where is the rim?'}</Text>
      <Text style={[font.body, { color: colors.textMuted, marginTop: space.xs, marginBottom: space.lg }]}>
        {box
          ? 'Makes are judged by this box. Drag a corner to fix it, or drag on the picture to draw a new one.'
          : "We couldn't find it. Drag on the picture to draw a box around the rim."}
      </Text>
      {noFrame ? (
        <Card testID="hoop-frame-error" style={{ marginBottom: space.lg }}>
          <Text style={font.h3}>The picture didn't load</Text>
          <Button testID="hoop-frame-retry" title="Load it again" variant="secondary" onPress={reloadFrame} style={{ marginTop: space.md }} />
        </Card>
      ) : (
        <>
          <HoopEditor
            frameUrl={frameUrl}
            frameW={preview.frame_w}
            frameH={preview.frame_h}
            box={box}
            onChange={(b) => {
              setBox(b);
              setEdited(true);
            }}
            onDraft={setDraft}
            onFrameError={() => setFrameFailed(true)}
          />
          {edited && proposed ? (
            <Button
              testID="hoop-reset"
              title="Use the suggested box"
              variant="ghost"
              small
              icon="refresh"
              onPress={() => {
                setBox(proposed);
                setEdited(false);
              }}
              style={{ alignSelf: 'flex-start', minHeight: 48 }}
            />
          ) : null}
          <View style={{ marginTop: space.lg }}>
            <RimGuide frameUrl={frameUrl} frame={{ w: preview.frame_w, h: preview.frame_h }} box={draft ?? box} />
          </View>
        </>
      )}
      {preview.proposal_reason && !edited ? (
        <Text style={[font.small, { marginTop: space.md }]} testID="hoop-reason">{preview.proposal_reason}</Text>
      ) : null}

      <View style={{ gap: space.md, marginTop: space.xl }}>
        <ErrorBanner message={error} testID="hoop-error" />
        <Button
          testID="hoop-confirm"
          title={edited || !proposed ? 'Use my box' : 'Looks right'}
          icon="checkmark"
          onPress={() => box && analyze(box)}
          disabled={!box || noFrame || !!busy}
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
