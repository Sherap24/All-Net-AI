import { Ionicons } from '@expo/vector-icons';
import { router, Stack, useLocalSearchParams } from 'expo-router';
import React, { useCallback, useEffect, useState } from 'react';
import { Pressable, RefreshControl, StyleSheet, Text, View } from 'react-native';
import { api, track } from '../../../src/api/client';
import { resolveMediaUrl } from '../../../src/api/config';
import type { CorrectionLabel, SessionDetail, Shot } from '../../../src/api/types';
import { sessionTitle } from '../../../src/components/SessionCard';
import { ShotReviewSheet } from '../../../src/components/ShotReviewSheet';
import { ShotRow } from '../../../src/components/ShotRow';
import { Segmented } from '../../../src/components/Segmented';
import { Button, Card, Chip, ErrorBanner, Field, Loading, LockedCard, Screen, SectionTitle, Stat } from '../../../src/components/ui';
import { VideoClip } from '../../../src/components/VideoClip';
import { confirmAsync, shareText } from '../../../src/lib/dialogs';
import { fmtDateTime, fmtDuration, fmtPct, parseTimeInput } from '../../../src/lib/format';
import { needsCall } from '../../../src/lib/shots';
import { useOnFocus } from '../../../src/lib/useOnFocus';
import { colors, display, font, radius, space } from '../../../src/theme';

const CAMERA_LABEL: Record<string, string> = { side: 'Side view', behind: 'Behind', baseline: 'Baseline', front: 'Front', other: 'Other angle' };

function shareSummary(s: SessionDetail) {
  const st = s.stats;
  const lines = [`🏀 ${sessionTitle(s)} — ${fmtDateTime(s.created_at)}`];
  if (st) {
    lines.push(`${st.made}/${st.made + st.missed} judged shots made (${fmtPct(st.make_pct)}) · ${st.attempts} attempts`);
    if (st.uncertain) lines.push(`${st.uncertain} shots uncertain`);
  }
  const top = s.insights?.[0]?.text;
  if (top) lines.push(top);
  lines.push('Tracked with All Net AI (beta)');
  return lines.join('\n');
}

export default function SessionDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const [s, setS] = useState<SessionDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [openShotId, setOpenShotId] = useState<number | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [missedOpen, setMissedOpen] = useState(false);
  const [missedTime, setMissedTime] = useState('');
  const [missedLabel, setMissedLabel] = useState<'made' | 'missed' | null>(null);
  const [missedErr, setMissedErr] = useState<string | null>(null);
  const [missedBusy, setMissedBusy] = useState(false);

  const load = useCallback(async () => {
    if (!id) return;
    try {
      const d = await api.session(id);
      setS(d);
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [id]);

  // Reload on focus too, so calls made in quick review show up when the player comes back.
  useOnFocus(load);
  useEffect(() => {
    if (id) track('session_viewed', { session_id: id });
  }, [id]);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 2500);
    return () => clearTimeout(t);
  }, [toast]);

  const replaceShot = (shot: Shot) =>
    setS((prev) => (prev ? { ...prev, shots: prev.shots.map((x) => (x.shot_id === shot.shot_id ? shot : x)) } : prev));

  const correct = async (label: CorrectionLabel) => {
    if (!id || openShotId == null) return;
    const updated = await api.correct(id, openShotId, label);
    replaceShot(updated);
    track('shot_corrected', { session_id: id, shot_id: openShotId, label });
    void load(); // refresh stats
  };

  const undo = async () => {
    if (!id || openShotId == null) return;
    await api.undoCorrection(id, openShotId);
    await load();
  };

  const onDelete = async () => {
    if (!id) return;
    const ok = await confirmAsync('Delete this session?', 'Its shots, clips and your corrections will be removed. This cannot be undone.', 'Delete', true);
    if (!ok) return;
    try {
      await api.deleteSession(id);
      router.replace('/');
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const onShare = async () => {
    if (!s) return;
    track('share_tapped', { session_id: s.id });
    const r = await shareText(shareSummary(s));
    if (r === 'copied') setToast('Summary copied to clipboard');
  };

  const submitMissed = async () => {
    if (!id) return;
    const t = parseTimeInput(missedTime);
    if (t == null) return setMissedErr('Enter the time like 1:23 or 83.');
    if (s?.duration_s != null && t > s.duration_s + 1) return setMissedErr(`The video is only ${fmtDuration(s.duration_s)} long.`);
    if (!missedLabel) return setMissedErr('Pick made or missed.');
    setMissedBusy(true);
    setMissedErr(null);
    try {
      await api.reportMissedShot(id, t, missedLabel);
      setMissedOpen(false);
      setMissedTime('');
      setMissedLabel(null);
      setToast('Thanks! We logged that shot.');
      void load();
    } catch (e) {
      setMissedErr((e as Error).message);
    } finally {
      setMissedBusy(false);
    }
  };

  const onRefresh = async () => {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  };

  if (!s) {
    return (
      <Screen testID="screen-session" edges={[]}>
        <ErrorBanner message={error} />
        {!error ? <Loading /> : null}
      </Screen>
    );
  }

  const st = s.stats;
  const locked = new Set(s.locked_features || []);
  const openShot = s.shots.find((x) => x.shot_id === openShotId) || null;
  const annotated = resolveMediaUrl(s.annotated_video_url);
  const notDone = s.status !== 'done';
  const toCall = s.status === 'done' ? needsCall(s.shots).length : 0;

  return (
    <Screen testID="screen-session" edges={[]} refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={colors.accent} />}>
      <Stack.Screen options={{ title: sessionTitle(s) }} />
      <Text style={font.h1} testID="session-title">{sessionTitle(s)}</Text>
      <Text style={[font.small, { marginTop: 4 }]}>
        {[fmtDateTime(s.created_at), fmtDuration(s.duration_s), s.camera_position ? CAMERA_LABEL[s.camera_position] : null].filter(Boolean).join(' · ')}
      </Text>
      {s.notes ? <Text style={[font.body, { color: colors.textMuted, marginTop: space.sm }]}>{s.notes}</Text> : null}
      <ErrorBanner message={error} />
      {toast ? (
        <View testID="toast" style={{ marginTop: space.md }}>
          <Chip text={toast} color={colors.text} bg={colors.surfaceAlt} icon="checkmark" />
        </View>
      ) : null}

      {notDone ? (
        <Card style={{ marginTop: space.lg }}>
          <Text style={font.h3}>{s.status === 'failed' ? 'Analysis failed' : 'Not analyzed yet'}</Text>
          {s.error ? <Text style={[font.small, { marginTop: 4 }]}>{s.error}</Text> : null}
          {s.status !== 'failed' ? (
            <Button testID="session-continue" title="Continue" small onPress={() => router.replace(s.status === 'uploaded' || s.status === 'preview_ready' ? `/session/${s.id}/hoop` : `/session/${s.id}/processing`)} style={{ marginTop: space.md, alignSelf: 'flex-start' }} />
          ) : null}
        </Card>
      ) : null}

      {st ? (
        <View testID="session-stats" style={{ marginTop: space.lg }}>
          <Text style={styles.hero} testID="session-make-pct">{fmtPct(st.make_pct)}</Text>
          <Text style={[font.body, { color: colors.textMuted, marginTop: 6 }]}>
            {st.made} made · {st.missed} missed · {st.attempts} shots{st.uncertain ? ` · ${st.uncertain} uncertain` : ''}
          </Text>
          <View style={{ flexDirection: 'row', marginTop: space.lg, gap: space.sm }}>
            <Card style={styles.tile}><Stat label="Shots" value={String(st.attempts)} testID="stat-attempts" /></Card>
            <Card style={styles.tile}><Stat label="Made" value={String(st.made)} color={colors.made} testID="stat-made" /></Card>
            <Card style={styles.tile}><Stat label="Missed" value={String(st.missed)} color={colors.missed} testID="stat-missed" /></Card>
            <Card style={styles.tile}><Stat label="Uncertain" value={String(st.uncertain)} color={colors.uncertain} testID="stat-uncertain" /></Card>
          </View>
          {!s.hoop_confirmed ? (
            <Text style={[font.small, { marginTop: space.md, color: colors.warn }]}>
              The hoop was skipped for this session, so shots stay uncertain. Call them yourself below.
            </Text>
          ) : null}
          {st.corrected ? <Text style={[font.tiny, { marginTop: space.sm }]}>Includes {st.corrected} of your calls. Make % counts judged shots only.</Text> : null}
        </View>
      ) : null}

      {toCall > 0 ? (
        <Pressable
          testID="session-review-cta"
          accessibilityRole="button"
          onPress={() => router.push(`/session/${s.id}/review`)}
          style={({ pressed }) => [styles.reviewCta, pressed && { opacity: 0.85 }]}
        >
          <Text style={styles.reviewText}>{toCall} {toCall === 1 ? 'shot needs' : 'shots need'} your call</Text>
          <Ionicons name="chevron-forward" size={20} color={colors.accent} />
        </Pressable>
      ) : null}

      <View style={{ flexDirection: 'row', gap: space.sm, marginTop: space.lg }}>
        <Button testID="session-share" title="Share" icon="share-outline" variant="secondary" small onPress={onShare} style={{ flex: 1 }} />
        <Button testID="session-delete" title="Delete" icon="trash-outline" variant="danger" small onPress={onDelete} style={{ flex: 1 }} />
      </View>

      {s.insights?.length ? (
        <>
          <SectionTitle>Insights</SectionTitle>
          <Card testID="session-insights">
            {s.insights.map((ins, i) => (
              <View key={ins.id || i} style={{ flexDirection: 'row', gap: space.sm, paddingVertical: 6 }}>
                <Ionicons name="bulb-outline" size={18} color={colors.accent} style={{ marginTop: 1 }} />
                <Text style={[font.body, { flex: 1 }]}>{ins.text}</Text>
              </View>
            ))}
            <Text style={[font.tiny, { marginTop: space.sm }]}>Beta estimates — tap a shot to fix anything we got wrong.</Text>
          </Card>
        </>
      ) : null}
      {locked.has('advanced_insights') ? (
        <View style={{ marginTop: space.md }}>
          <LockedCard title="Advanced insights" description="Streaks, hot and cold zones and session-over-session comparisons." testID="locked-advanced-insights" />
        </View>
      ) : null}

      {annotated ? (
        <>
          <SectionTitle>Annotated video</SectionTitle>
          <VideoClip uri={annotated} testID="annotated-video" />
        </>
      ) : locked.has('shot_clips') ? (
        <View style={{ marginTop: space.lg }}>
          <LockedCard title="Annotated video & shot clips" description="Watch every shot with the ball path and outcome drawn on." testID="locked-shot-clips-session" />
        </View>
      ) : null}
      {locked.has('form_metrics') ? (
        <View style={{ marginTop: space.md }}>
          <LockedCard title="Form metrics" description="Elbow, knee and release-height estimates for each shot." testID="locked-form-session" />
        </View>
      ) : null}

      {s.status === 'done' ? (
        <>
          <SectionTitle right={<Text style={font.small}>{s.shots.length} detected</Text>}>Shots</SectionTitle>
          {s.shots.length === 0 ? (
            <Text style={font.small}>No shots detected. If the app missed some, report them below.</Text>
          ) : (
            <View testID="shot-list">
              {s.shots.map((shot) => (
                <ShotRow key={shot.shot_id} shot={shot} onPress={() => setOpenShotId(shot.shot_id)} />
              ))}
            </View>
          )}

          {!missedOpen ? (
            <Button testID="missed-open" title="Report a shot the app missed" icon="add-circle-outline" variant="secondary" onPress={() => setMissedOpen(true)} style={{ marginTop: space.lg }} />
          ) : (
            <Card testID="missed-form" style={{ marginTop: space.lg }}>
              <Text style={[font.h3, { marginBottom: space.md }]}>Report a missed shot</Text>
              <ErrorBanner message={missedErr} testID="missed-error" />
              <Field label="When in the video?" testID="missed-time" value={missedTime} onChangeText={setMissedTime} placeholder="e.g. 1:23" keyboardType="numbers-and-punctuation" />
              <Segmented label="Result" testID="missed-label" options={[{ value: 'made', label: 'Made' }, { value: 'missed', label: 'Missed' }]} value={missedLabel} onChange={setMissedLabel} />
              <View style={{ flexDirection: 'row', gap: space.sm }}>
                <Button testID="missed-cancel" title="Cancel" variant="ghost" onPress={() => setMissedOpen(false)} style={{ flex: 1 }} />
                <Button testID="missed-submit" title="Report shot" onPress={submitMissed} loading={missedBusy} style={{ flex: 1 }} />
              </View>
            </Card>
          )}
        </>
      ) : null}

      <ShotReviewSheet
        key={openShot?.shot_id ?? 'none'}
        shot={openShot}
        formLocked={locked.has('form_metrics')}
        clipsLocked={locked.has('shot_clips')}
        onClose={() => setOpenShotId(null)}
        onCorrect={correct}
        onUndo={undo}
      />
    </Screen>
  );
}

const styles = StyleSheet.create({
  hero: { fontFamily: display.heavy, fontSize: 112, lineHeight: 104, color: colors.accent, paddingTop: 8 },
  tile: { flex: 1, padding: space.md },
  reviewCta: {
    marginTop: space.lg,
    minHeight: 56,
    borderRadius: radius.lg,
    borderWidth: 1.5,
    borderColor: colors.accent,
    paddingHorizontal: space.lg,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
  reviewText: { color: colors.accent, fontSize: 15, fontWeight: '700' },
});
