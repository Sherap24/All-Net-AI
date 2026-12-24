import { Ionicons } from '@expo/vector-icons';
import * as Haptics from 'expo-haptics';
import React, { useEffect } from 'react';
import { Animated, Platform, StyleSheet, Text, View } from 'react-native';
import type { SessionStats, Shot } from '../../api/types';
import { fmtPct } from '../../lib/format';
import { bestRun } from '../../lib/recap';
import { sessionStats } from '../../lib/stats';
import { colors, font, space, tnum } from '../../theme';
import { Actions, type DockAction } from '../Actions';
import type { IconName } from '../ui';
import { useCountUp, useEnter } from '../score/motion';
import { MarkLegend, marksOf, ShotStrip, type Mark } from '../score/ShotMarks';

export interface RecapRow {
  icon: IconName;
  title: string;
  sub: string;
  /** Volt, for the ring closing only. */
  accent?: boolean;
  testID?: string;
}

const pctOf = (made: number, judged: number) => (judged ? `${Math.round((100 * made) / judged)}%` : '–');
const count = (marks: Mark[]) => {
  const made = marks.filter((m) => m === 'made').length;
  return { made, judged: made + marks.filter((m) => m === 'missed').length };
};

/** "Strong finish: 12 of your last 15 went in, 6 in a row." Null for short sessions. */
export function finishLine(marks: Mark[]): string | null {
  const judged = marks.filter((m) => m !== 'open');
  if (judged.length < 15) return null;
  const last = judged.slice(-15);
  const made = last.filter((m) => m === 'made').length;
  const all = count(marks);
  const run = bestRun(marks.map((m) => (m === 'open' ? null : m)));
  const strong = made / 15 > all.made / all.judged + 0.05;
  return `${strong ? 'Strong finish: ' : ''}${made} of your last 15 judged went in${run >= 3 ? `, ${run} in a row` : ''}.`;
}

function Half({ title, marks, index }: { title: string; marks: Mark[]; index: number }) {
  const c = count(marks);
  const enter = useEnter(index, { delay: 700, step: 120 });
  return (
    <Animated.View style={[{ marginTop: space.lg, gap: 8 }, enter]}>
      <View style={styles.halfHead}>
        <Text style={font.small}>{title}</Text>
        <Text style={[font.small, { color: colors.text }, tnum]}>{c.judged ? `${c.made} of ${c.judged} · ${pctOf(c.made, c.judged)}` : 'No calls'}</Text>
      </View>
      <ShotStrip marks={marks} size={11} gap={4} label={`${title}: ${c.made} of ${c.judged} judged went in`} />
    </Animated.View>
  );
}

function Row({ row, index }: { row: RecapRow; index: number }) {
  const enter = useEnter(index, { delay: 1100, step: 90 });
  return (
    <Animated.View style={[styles.row, enter]} testID={row.testID} accessible accessibilityLabel={`${row.title}. ${row.sub}`}>
      <View style={styles.rowIcon}>
        <Ionicons name={row.icon} size={22} color={row.accent ? colors.accent : colors.text} />
      </View>
      <View style={{ flex: 1 }}>
        <Text style={font.bodyStrong}>{row.title}</Text>
        <Text style={font.small}>{row.sub}</Text>
      </View>
    </Animated.View>
  );
}

/**
 * The top of a session, revealed in order: the count of makes over judged shots, the shots in two halves, then
 * what the session did for the day (ring, rest day, streak, records). Every number keeps its denominator.
 */
export function RecapHero({
  shots,
  stats,
  origin,
  celebrate,
  rows = [],
  primary,
  secondary,
}: {
  shots: Shot[];
  /** The server's totals, which also count shots the player reported. */
  stats?: SessionStats | null;
  /** Who made the calls, in words. */
  origin: string;
  /** Just finished: play the reveal and the success haptic. */
  celebrate: boolean;
  rows?: RecapRow[];
  primary: DockAction;
  secondary?: DockAction;
}) {
  const st = sessionStats(shots, stats ?? null);
  const shown = useCountUp(st.made, { duration: 900 });
  const marks = marksOf(shots);
  const mid = Math.ceil(marks.length / 2);
  const finish = finishLine(marks);
  const closed = rows.some((r) => r.accent);
  useEffect(() => {
    if (celebrate && closed && Platform.OS !== 'web') {
      const t = setTimeout(() => void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => {}), 1100);
      return () => clearTimeout(t);
    }
  }, [celebrate, closed]);

  return (
    <View>
      {st.judged ? (
        <View accessible accessibilityLabel={`${st.made} of ${st.judged} judged went in, ${fmtPct(st.make_pct)}`}>
          <Text testID="recap-judged" style={styles.heroLine}>
            <Text style={font.hero} maxFontSizeMultiplier={1}>{shown}</Text>
            <Text style={font.h2}>{`  of\u00a0${st.judged}\u00a0judged\u00a0went\u00a0in`}</Text>
          </Text>
          <Text testID="recap-pct" style={[font.d3, { color: colors.accent, marginTop: 4 }]}>{fmtPct(st.make_pct)}</Text>
        </View>
      ) : (
        <>
          <Text testID="recap-pct" style={[font.d2, { marginBottom: space.sm }]}>No calls yet</Text>
          <Text style={font.h2} testID="recap-judged">No shots judged yet</Text>
        </>
      )}
      <Text style={[font.small, { marginTop: space.sm }]} testID="recap-pending">
        {st.pending ? `${st.pending} still to call. ` : ''}
        {st.attempts} {st.attempts === 1 ? 'attempt' : 'attempts'}
        {st.uncertain && !st.pending ? `, ${st.uncertain} can't tell` : ''}.
      </Text>

      {marks.length ? (
        <View testID="recap-tape">
          {marks.length >= 6 ? (
            <View testID="recap-halves">
              <Half title={`First ${mid}`} marks={marks.slice(0, mid)} index={0} />
              <Half title={`Last ${marks.length - mid}`} marks={marks.slice(mid)} index={1} />
            </View>
          ) : (
            <View style={{ marginTop: space.lg }}>
              <ShotStrip marks={marks} />
            </View>
          )}
          <View style={{ marginTop: space.md }}>
            <MarkLegend open={st.pending ? 'No call yet' : "Can't tell"} />
          </View>
        </View>
      ) : null}

      {finish ? <Text style={[font.body, { marginTop: space.lg }]} testID="recap-finish">{finish}</Text> : null}

      {rows.length ? (
        <View style={{ marginTop: space.md }} testID="recap-rows">
          {rows.map((r, i) => (
            <Row key={r.title} row={r} index={i} />
          ))}
        </View>
      ) : null}

      <Text style={[font.small, { marginTop: space.lg }]} testID="recap-origin">{origin}</Text>

      <View style={{ marginTop: space.lg }}>
        <Actions primary={primary} secondary={secondary} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  heroLine: { marginTop: space.sm },
  halfHead: { flexDirection: 'row', justifyContent: 'space-between' },
  row: { flexDirection: 'row', alignItems: 'center', gap: 14, minHeight: 60, borderTopWidth: 1, borderColor: colors.border, paddingVertical: 6 },
  rowIcon: { width: 40, height: 40, alignItems: 'center', justifyContent: 'center' },
});
