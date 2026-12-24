import { Ionicons } from '@expo/vector-icons';
import React from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import type { SessionSummary } from '../api/types';
import { fmtPct } from '../lib/format';
import { judgedLine, judgedShort } from '../lib/recap';
import { colors, display, font, space, tnum } from '../theme';
import { StatusChip } from './chips';
import { Chip, ProgressBar } from './ui';

export function sessionTitle(s: { title: string | null; created_at: string }) {
  if (s.title && s.title.trim()) return s.title;
  const d = new Date(s.created_at);
  const h = d.getHours();
  const part = h < 12 ? 'Morning' : h < 17 ? 'Afternoon' : 'Evening';
  return `${part} session`;
}

/** "This morning, 9:05 am", "Yesterday, 6:10 pm" or "Mon, Dec 21, 6:10 pm". */
export function whenLine(iso: string, now = new Date()): string {
  const d = new Date(iso);
  if (isNaN(d.getTime())) return '';
  const time = d.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' }).toLowerCase();
  const day = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const h = d.getHours();
  if (day === today) return `${h < 12 ? 'This morning' : h < 17 ? 'This afternoon' : 'This evening'}, ${time}`;
  if (today - day <= 864e5 + 36e5) return `Yesterday, ${time}`;
  return `${d.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })}, ${time}`;
}

/** One session as a row: when, how many judged went in, the % on the right. */
export function SessionCard({ s, onPress, index }: { s: SessionSummary; onPress: () => void; index: number }) {
  const st = s.stats;
  const busy = s.status === 'queued' || s.status === 'processing';
  const toReview = s.status === 'done' ? (st?.to_review ?? 0) : 0;
  const judged = st ? st.made + st.missed : 0;
  return (
    <Pressable
      testID={`session-card-${index}`}
      accessibilityRole="button"
      accessibilityLabel={`Open ${sessionTitle(s)}, ${whenLine(s.created_at)}${st ? `, ${judgedLine(st.made, judged)}` : ''}${toReview ? `, ${toReview} shots to review` : ''}`}
      onPress={onPress}
      style={({ pressed }) => [styles.row, pressed && { backgroundColor: colors.surface }]}
    >
      <View style={{ flex: 1, gap: 2 }}>
        <Text style={font.small} numberOfLines={1}>
          {whenLine(s.created_at)}
          {s.title && s.title.trim() ? ` · ${s.title}` : ''}
        </Text>
        {st ? (
          <Text style={font.body}>
            {judgedShort(st.made, judged)}
            {st.attempts ? <Text style={{ color: colors.textMuted }}>{` · ${st.attempts} shots`}</Text> : null}
          </Text>
        ) : null}
        {s.status !== 'done' || toReview > 0 ? (
          <View style={{ marginTop: 4, flexDirection: 'row', gap: space.sm, flexWrap: 'wrap' }}>
            {s.status !== 'done' ? <StatusChip status={s.status} progress={s.progress} testID={`session-status-${index}`} /> : null}
            {toReview > 0 ? <Chip text={`${toReview} to review`} color={colors.text} bg={colors.surfaceAlt} icon="eye-outline" testID={`session-to-review-${index}`} /> : null}
          </View>
        ) : null}
        {busy ? (
          <View style={{ marginTop: space.sm }}>
            <ProgressBar value={s.progress ?? 0} />
          </View>
        ) : null}
        {s.status === 'failed' && s.error ? (
          <Text style={[font.small, { color: colors.danger, marginTop: space.xs }]} numberOfLines={2}>
            {s.error}
          </Text>
        ) : null}
      </View>
      {st && judged ? <Text style={styles.pct}>{fmtPct(st.make_pct)}</Text> : null}
      <Ionicons name="chevron-forward" size={18} color={colors.textMuted} />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 72, paddingVertical: 12, borderTopWidth: 1, borderColor: colors.border },
  pct: { fontFamily: display.num, fontSize: 26, lineHeight: 30, color: colors.text, ...tnum },
});
