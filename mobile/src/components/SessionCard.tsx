import { Ionicons } from '@expo/vector-icons';
import { Image } from 'react-native';
import React from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { resolveMediaUrl } from '../api/config';
import type { SessionSummary } from '../api/types';
import { fmtDateTime, fmtDuration, fmtPct } from '../lib/format';
import { colors, display, font, radius, space } from '../theme';
import { StatusChip } from './chips';
import { Chip, ProgressBar } from './ui';

export function sessionTitle(s: { title: string | null; created_at: string }) {
  if (s.title && s.title.trim()) return s.title;
  const d = new Date(s.created_at);
  const h = d.getHours();
  const part = h < 12 ? 'Morning' : h < 17 ? 'Afternoon' : 'Evening';
  return `${part} shootaround`;
}

export function SessionCard({ s, onPress, index }: { s: SessionSummary; onPress: () => void; index: number }) {
  const thumb = resolveMediaUrl(s.thumbnail_url);
  const st = s.stats;
  const busy = s.status === 'queued' || s.status === 'processing';
  const toReview = s.status === 'done' ? (st?.to_review ?? 0) : 0;
  return (
    <Pressable
      testID={`session-card-${index}`}
      accessibilityRole="button"
      accessibilityLabel={`Open session ${sessionTitle(s)}${toReview ? `, ${toReview} shots to review` : ''}`}
      onPress={onPress}
      style={({ pressed }) => [styles.card, pressed && { opacity: 0.85 }]}
    >
      <View style={styles.row}>
        <View style={styles.thumb}>
          {thumb ? (
            <Image source={{ uri: thumb }} style={StyleSheet.absoluteFill} resizeMode="cover" />
          ) : (
            <Ionicons name="basketball" size={28} color={colors.textFaint} />
          )}
        </View>
        <View style={{ flex: 1 }}>
          <Text style={font.h3} numberOfLines={1}>
            {sessionTitle(s)}
          </Text>
          <Text style={[font.small, { marginTop: 2 }]}>
            {fmtDateTime(s.created_at)} · {fmtDuration(s.duration_s)}
          </Text>
          <View style={{ marginTop: 6, flexDirection: 'row', gap: space.sm, flexWrap: 'wrap' }}>
            <StatusChip status={s.status} progress={s.progress} testID={`session-status-${index}`} />
            {toReview > 0 ? (
              <Chip text={`${toReview} to review`} color={colors.onAccent} bg={colors.accent} icon="eye" testID={`session-to-review-${index}`} />
            ) : null}
          </View>
        </View>
      </View>
      {busy ? (
        <View style={{ marginTop: space.md }}>
          <ProgressBar value={s.progress ?? 0} />
        </View>
      ) : null}
      {s.status === 'failed' && s.error ? (
        <Text style={[font.small, { color: colors.missed, marginTop: space.sm }]} numberOfLines={2}>
          {s.error}
        </Text>
      ) : null}
      {st ? (
        <View style={styles.stats}>
          <Metric label="Attempts" value={String(st.attempts)} />
          <Metric label="Made" value={String(st.made)} />
          <Metric label="Make %" value={fmtPct(st.make_pct)} accent />
          {st.uncertain ? <Metric label="Uncertain" value={String(st.uncertain)} /> : null}
        </View>
      ) : null}
    </Pressable>
  );
}

function Metric({ label, value, accent }: { label: string; value: string; accent?: boolean }) {
  return (
    <View style={{ marginRight: space.xl }}>
      <Text style={styles.metricLabel}>{label}</Text>
      <Text style={[styles.metricValue, accent && { color: colors.accent }]}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: colors.surface,
    borderRadius: radius.lg,
    padding: space.lg,
    marginBottom: space.md,
  },
  row: { flexDirection: 'row', gap: space.md },
  thumb: {
    width: 72,
    height: 72,
    borderRadius: radius.md,
    backgroundColor: colors.surfaceAlt,
    overflow: 'hidden',
    alignItems: 'center',
    justifyContent: 'center',
  },
  stats: {
    flexDirection: 'row',
    marginTop: space.md,
    paddingTop: space.md,
    borderTopWidth: 1,
    borderTopColor: colors.border,
  },
  metricLabel: { fontSize: 11, color: colors.textMuted, textTransform: 'uppercase', letterSpacing: 0.5 },
  metricValue: { fontFamily: display.heavy, fontSize: 26, lineHeight: 28, color: colors.text, marginTop: 2 },
});
