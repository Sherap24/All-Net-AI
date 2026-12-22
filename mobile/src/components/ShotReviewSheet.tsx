import { Ionicons } from '@expo/vector-icons';
import React, { useState } from 'react';
import { Image, Modal, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { resolveMediaUrl } from '../api/config';
import type { CorrectionLabel, Shot } from '../api/types';
import { fmtConfidence, fmtTime } from '../lib/format';
import { colors, font, maxContentWidth, radius, space } from '../theme';
import { OutcomeChip } from './chips';
import { Button, ErrorBanner, LockedCard } from './ui';
import { VideoClip } from './VideoClip';

// Display order and labels for the form proxies. Keys not listed here are
// internal (threshold_basis, notes, ...) and are not shown.
const FORM_LABELS: Array<[string, string]> = [
  ['elbow_angle_deg', 'Elbow angle'],
  ['knee_flexion_deg', 'Knee bend'],
  ['knee_bend_category', 'Knee loading'],
  ['release_height_ratio', 'Release above shoulder'],
  ['release_above_head_ratio', 'Release above head'],
  ['torso_lean_deg', 'Torso lean'],
  ['follow_through_s', 'Follow-through'],
  ['shooting_side', 'Shooting hand'],
];

const humanize = (t: string) => t.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase());

function fmtFormValue(k: string, v: unknown): string | null {
  if (typeof v === 'number' && isFinite(v)) {
    if (k.endsWith('_deg')) return `${v.toFixed(0)}°`;
    if (k.endsWith('_ratio')) return `${v.toFixed(2)} torso`;
    if (k.endsWith('_s')) return `${v.toFixed(1)} s`;
    return v.toFixed(2);
  }
  if (typeof v === 'string' && v.trim()) return humanize(v.trim());
  return null;
}

function formRows(form: Shot['form']): Array<[string, string]> {
  if (!form) return [];
  const rows: Array<[string, string]> = [];
  for (const [k, label] of FORM_LABELS) {
    const text = fmtFormValue(k, form[k]);
    if (text) rows.push([label, text]);
  }
  return rows;
}

function formTags(form: Shot['form']): string[] {
  if (!form) return [];
  const tags = [form.feedback_tags, form.descriptive_tags]
    .flatMap((t) => (Array.isArray(t) ? t : []))
    .filter((t): t is string => typeof t === 'string' && t.trim() !== '');
  return [...new Set(tags)].map(humanize);
}

const ACTIONS: Array<{ label: CorrectionLabel; title: string; icon: React.ComponentProps<typeof Ionicons>['name'] }> = [
  { label: 'made', title: 'Made', icon: 'checkmark-circle' },
  { label: 'missed', title: 'Missed', icon: 'close-circle' },
  { label: 'not_a_shot', title: 'Not a shot', icon: 'remove-circle' },
  { label: 'cant_tell', title: "Can't tell", icon: 'help-circle' },
];

export function ShotReviewSheet({
  shot,
  formLocked,
  clipsLocked,
  onClose,
  onCorrect,
  onUndo,
}: {
  shot: Shot | null;
  formLocked: boolean;
  clipsLocked: boolean;
  onClose: () => void;
  onCorrect: (label: CorrectionLabel) => Promise<void>;
  onUndo: () => Promise<void>;
}) {
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  if (!shot) return null;
  const clip = resolveMediaUrl(shot.clip_url);
  const thumb = resolveMediaUrl(shot.thumbnail_url);
  const formEntries = formRows(shot.form);
  const tags = formTags(shot.form);

  const run = async (key: string, fn: () => Promise<void>) => {
    setBusy(key);
    setErr(null);
    try {
      await fn();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  return (
    <Modal visible transparent animationType="slide" onRequestClose={onClose}>
      <View style={styles.backdrop}>
        <Pressable style={StyleSheet.absoluteFill} onPress={onClose} accessibilityLabel="Close shot review" testID="shot-sheet-backdrop" />
        <View style={styles.sheet} testID="shot-sheet">
          <ScrollView contentContainerStyle={{ padding: space.lg }}>
            <View style={styles.header}>
              <Text style={font.h2}>Shot #{shot.shot_id}</Text>
              <Text style={font.small}>at {fmtTime(shot.release_time_s)}</Text>
              <View style={{ flex: 1 }} />
              <Pressable onPress={onClose} testID="shot-sheet-close" accessibilityRole="button" accessibilityLabel="Close" style={{ width: 48, height: 48, alignItems: 'flex-end', justifyContent: 'center' }}>
                <Ionicons name="close" size={24} color={colors.text} />
              </Pressable>
            </View>

            {clip ? (
              <VideoClip uri={clip} testID="shot-clip" />
            ) : thumb ? (
              <Image source={{ uri: thumb }} style={styles.media} resizeMode="contain" testID="shot-thumb" />
            ) : (
              <View style={[styles.media, { alignItems: 'center', justifyContent: 'center' }]}>
                <Ionicons name="basketball-outline" size={40} color={colors.textFaint} />
              </View>
            )}
            {!clip && clipsLocked ? (
              <View style={{ marginTop: space.sm }}>
                <LockedCard title="Shot clips" description="Replay each shot as a short clip." testID="locked-shot-clips" />
              </View>
            ) : null}

            <View style={[styles.header, { marginTop: space.lg }]}>
              <OutcomeChip outcome={shot.final_outcome} testID="sheet-final-outcome" />
              <Text style={font.small}>App said {shot.outcome} · {fmtConfidence(shot.outcome_confidence)}</Text>
            </View>
            {shot.reason ? <Text style={[font.body, { color: colors.textMuted, marginTop: space.sm }]}>{shot.reason}</Text> : null}

            <Text style={[font.h3, { marginTop: space.xl, marginBottom: space.sm }]}>What really happened?</Text>
            <Text style={[font.small, { marginBottom: space.md }]}>Your answer fixes this session's stats{'\n'}and helps us improve the model if you opted in.</Text>
            <ErrorBanner message={err} />
            <View style={styles.grid}>
              {ACTIONS.map((a) => {
                const active = shot.correction === a.label;
                return (
                  <Button
                    key={a.label}
                    testID={`correct-${a.label}`}
                    title={a.title}
                    icon={a.icon}
                    variant={active ? 'primary' : 'secondary'}
                    loading={busy === a.label}
                    disabled={!!busy && busy !== a.label}
                    onPress={() => run(a.label, () => onCorrect(a.label))}
                    style={styles.gridBtn}
                    accessibilityLabel={`Mark shot as ${a.title}`}
                  />
                );
              })}
            </View>
            {shot.correction ? (
              <Button
                testID="correct-undo"
                title="Undo my correction"
                icon="arrow-undo"
                variant="ghost"
                loading={busy === 'undo'}
                onPress={() => run('undo', onUndo)}
                style={{ marginTop: space.sm }}
              />
            ) : null}

            {formEntries.length ? (
              <View style={{ marginTop: space.xl }} testID="shot-form">
                <Text style={[font.h3, { marginBottom: space.sm }]}>Form (beta)</Text>
                {formEntries.map(([label, text]) => (
                  <View key={label} style={styles.formRow}>
                    <Text style={font.small}>{label}</Text>
                    <Text style={font.body}>{text}</Text>
                  </View>
                ))}
                {tags.length ? (
                  <View style={styles.tags} testID="shot-form-tags">
                    {tags.map((t) => (
                      <Text key={t} style={styles.tag}>{t}</Text>
                    ))}
                  </View>
                ) : null}
              </View>
            ) : formLocked ? (
              <View style={{ marginTop: space.xl }}>
                <LockedCard title="Form metrics" description="Elbow, knee and release-height estimates for each shot." testID="locked-form" />
              </View>
            ) : null}
          </ScrollView>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: { flex: 1, backgroundColor: 'rgba(0,0,0,0.6)', justifyContent: 'flex-end', alignItems: 'center' },
  sheet: {
    width: '100%',
    maxWidth: maxContentWidth,
    maxHeight: '92%',
    backgroundColor: colors.surface,
    borderTopLeftRadius: radius.lg * 1.5,
    borderTopRightRadius: radius.lg * 1.5,
    borderWidth: 1,
    borderColor: colors.border,
  },
  header: { flexDirection: 'row', alignItems: 'center', gap: space.sm, marginBottom: space.md, flexWrap: 'wrap' },
  media: { width: '100%', aspectRatio: 16 / 9, backgroundColor: '#000', borderRadius: radius.md },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  gridBtn: { flexGrow: 1, flexBasis: '45%' },
  formRow: { flexDirection: 'row', justifyContent: 'space-between', paddingVertical: 6, borderBottomWidth: 1, borderBottomColor: colors.border },
  tags: { flexDirection: 'row', flexWrap: 'wrap', gap: space.xs, marginTop: space.md },
  tag: {
    fontSize: 12,
    color: colors.textMuted,
    backgroundColor: colors.surfaceAlt,
    borderRadius: radius.pill,
    paddingHorizontal: 10,
    paddingVertical: 4,
    overflow: 'hidden',
  },
});
