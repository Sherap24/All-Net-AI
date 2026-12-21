import { Ionicons } from '@expo/vector-icons';
import { router, useLocalSearchParams } from 'expo-router';
import React, { useEffect, useState } from 'react';
import { Image, Pressable, StyleSheet, Text, View } from 'react-native';
import { api, track } from '../../../src/api/client';
import { resolveMediaUrl } from '../../../src/api/config';
import type { CorrectionLabel, Shot } from '../../../src/api/types';
import { Bounce } from '../../../src/components/Bounce';
import { Button, ErrorBanner, Loading, Screen } from '../../../src/components/ui';
import { VideoClip } from '../../../src/components/VideoClip';
import { fmtTime } from '../../../src/lib/format';
import { needsCall, friendlyReason } from '../../../src/lib/shots';
import { colors, display, font, radius, space } from '../../../src/theme';

/**
 * Quick review: one uncertain shot at a time, answered with one tap.
 * Every answer is a correction, so it fixes the stats and (with consent) trains the model.
 */
export default function QuickReview() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const [queue, setQueue] = useState<Shot[] | null>(null);
  const [clipsLocked, setClipsLocked] = useState(false);
  const [i, setI] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!id) return;
    api
      .session(id)
      .then((s) => {
        setQueue(needsCall(s.shots));
        setClipsLocked((s.locked_features || []).includes('shot_clips'));
      })
      .catch((e) => setError((e as Error).message));
  }, [id]);

  const close = () => (router.canGoBack() ? router.back() : router.replace(`/session/${id}`));

  const answer = async (label: CorrectionLabel) => {
    if (!id || !queue || busy) return;
    const shot = queue[i];
    setBusy(true);
    setError(null);
    try {
      await api.correct(id, shot.shot_id, label);
      track('shot_corrected', { session_id: id, shot_id: shot.shot_id, label, via: 'quick_review' });
      setI((n) => n + 1);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (!queue) {
    return (
      <Screen testID="screen-review">
        <ErrorBanner message={error} />
        {!error ? <Loading /> : null}
      </Screen>
    );
  }

  const done = i >= queue.length;
  if (done) {
    return (
      <Screen testID="screen-review" contentStyle={{ alignItems: 'center', paddingTop: space.xxl * 2 }}>
        <Bounce pose="cheer" size={170} testID="review-done-bounce" />
        <Text style={[font.h1, { marginTop: space.lg, textAlign: 'center' }]}>{queue.length ? 'All caught up' : 'Nothing to call'}</Text>
        <Text style={[font.small, { textAlign: 'center', marginTop: space.sm, maxWidth: 300 }]}>
          {queue.length ? `You called ${queue.length} ${queue.length === 1 ? 'shot' : 'shots'}. Your stats are updated.` : 'Every shot in this session already has a call.'}
        </Text>
        <Button testID="review-finish" title="Back to session" onPress={close} style={{ marginTop: space.xl, alignSelf: 'stretch' }} />
      </Screen>
    );
  }

  const shot = queue[i];
  const clip = clipsLocked ? null : resolveMediaUrl(shot.clip_url);
  const thumb = resolveMediaUrl(shot.thumbnail_url);

  return (
    <Screen testID="screen-review">
      <View style={styles.top}>
        <Pressable testID="review-close" accessibilityRole="button" accessibilityLabel="Close" onPress={close} style={styles.iconBtn}>
          <Ionicons name="close" size={22} color={colors.text} />
        </Pressable>
        <View style={styles.segs} accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: queue.length, now: i + 1 }}>
          {queue.map((q, n) => (
            <View key={q.shot_id} style={[styles.seg, n <= i && { backgroundColor: colors.accent }]} />
          ))}
        </View>
        <Text style={[font.small, { width: 44, textAlign: 'right' }]}>{i + 1}/{queue.length}</Text>
      </View>

      <Text style={[font.h1, { fontSize: 40, lineHeight: 42, marginTop: space.lg }]}>Did it go in?</Text>
      <Text style={[font.small, { marginTop: 4 }]}>Shot {shot.shot_id} · {fmtTime(shot.release_time_s)}</Text>
      <Text style={[font.body, { color: colors.textMuted, marginTop: 4, marginBottom: space.md }]} testID="review-reason">
        {friendlyReason(shot.reason)}
      </Text>

      <View style={styles.media} testID="review-media">
        {clip ? (
          <VideoClip uri={clip} testID="review-clip" />
        ) : thumb ? (
          <Image source={{ uri: thumb }} style={{ width: '100%', aspectRatio: 16 / 9 }} resizeMode="contain" accessibilityLabel={`Frame from shot ${shot.shot_id}`} />
        ) : (
          <View style={{ aspectRatio: 16 / 9, alignItems: 'center', justifyContent: 'center' }}>
            <Text style={font.small}>No clip for this shot</Text>
          </View>
        )}
      </View>

      <ErrorBanner message={error} testID="review-error" />

      <View style={{ flexDirection: 'row', gap: space.md, marginTop: space.lg }}>
        <Pressable testID="review-missed" accessibilityRole="button" accessibilityLabel="Miss" disabled={busy} onPress={() => answer('missed')} style={({ pressed }) => [styles.big, styles.miss, pressed && { opacity: 0.8 }]}>
          <Ionicons name="close" size={26} color={colors.text} />
          <Text style={[styles.bigText, { color: colors.text }]}>Miss</Text>
        </Pressable>
        <Pressable testID="review-made" accessibilityRole="button" accessibilityLabel="Make" disabled={busy} onPress={() => answer('made')} style={({ pressed }) => [styles.big, styles.make, pressed && { opacity: 0.8 }]}>
          <Ionicons name="checkmark" size={26} color={colors.onAccent} />
          <Text style={[styles.bigText, { color: colors.onAccent }]}>Make</Text>
        </Pressable>
      </View>
      <View style={{ flexDirection: 'row', justifyContent: 'center', gap: space.xl, marginTop: space.lg }}>
        <Pressable testID="review-not-a-shot" accessibilityRole="button" onPress={() => answer('not_a_shot')} hitSlop={8}>
          <Text style={styles.link}>Not a shot</Text>
        </Pressable>
        <Pressable testID="review-cant-tell" accessibilityRole="button" onPress={() => answer('cant_tell')} hitSlop={8}>
          <Text style={styles.link}>Can't tell</Text>
        </Pressable>
      </View>
      <Text style={[font.tiny, { textAlign: 'center', marginTop: space.md }]}>Every call fixes your stats and teaches the AI.</Text>
    </Screen>
  );
}

const styles = StyleSheet.create({
  top: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  iconBtn: { width: 44, height: 44, borderRadius: 22, backgroundColor: '#171B20', alignItems: 'center', justifyContent: 'center' },
  segs: { flex: 1, flexDirection: 'row', gap: 5 },
  seg: { flex: 1, height: 5, borderRadius: 3, backgroundColor: colors.border },
  media: { borderRadius: radius.xl, overflow: 'hidden', backgroundColor: colors.surface },
  big: { flex: 1, height: 72, borderRadius: radius.lg, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 10 },
  miss: { backgroundColor: '#1E2329' },
  make: { backgroundColor: colors.accent },
  bigText: { fontFamily: display.heavy, fontSize: 28, lineHeight: 30, textTransform: 'uppercase' },
  link: { color: colors.text, fontSize: 14, fontWeight: '600', textDecorationLine: 'underline' },
});
