import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import Svg, { Circle, Line } from 'react-native-svg';
import { colors, font } from '../../theme';

/** made: filled dot. missed: slashed ring. open: a dash, for can't tell or not called yet. */
export type Mark = 'made' | 'missed' | 'open';

/** One outcome mark. Shape carries the meaning, so it reads without colour. */
export function ShotMark({ mark, size = 12 }: { mark: Mark; size?: number }) {
  return (
    <Svg width={size} height={size} viewBox="0 0 12 12">
      {mark === 'made' ? <Circle cx={6} cy={6} r={5} fill={colors.made} /> : null}
      {mark === 'missed' ? (
        <>
          <Circle cx={6} cy={6} r={4.6} fill="none" stroke={colors.missed} strokeWidth={1.5} />
          <Line x1={2.9} y1={9.1} x2={9.1} y2={2.9} stroke={colors.missed} strokeWidth={1.5} />
        </>
      ) : null}
      {mark === 'open' ? <Line x1={3} y1={6} x2={9} y2={6} stroke={colors.uncertain} strokeWidth={2} strokeLinecap="round" /> : null}
    </Svg>
  );
}

/** Every shot in order, wrapping onto as many rows as it needs. */
export function ShotStrip({ marks, size = 12, gap = 6, testID, label }: { marks: Mark[]; size?: number; gap?: number; testID?: string; label?: string }) {
  const made = marks.filter((m) => m === 'made').length;
  const missed = marks.filter((m) => m === 'missed').length;
  return (
    <View
      style={[styles.strip, { gap }]}
      testID={testID}
      accessible
      accessibilityRole="image"
      accessibilityLabel={label ?? `${marks.length} shots in order: ${made} made, ${missed} missed, ${marks.length - made - missed} with no call`}
    >
      {marks.map((m, i) => (
        <ShotMark key={i} mark={m} size={size} />
      ))}
    </View>
  );
}

export function MarkLegend({ open = "Can't tell" }: { open?: string }) {
  return (
    <View style={styles.legend} importantForAccessibility="no-hide-descendants" accessibilityElementsHidden>
      {(
        [
          ['made', 'Make'],
          ['missed', 'Miss'],
          ['open', open],
        ] as const
      ).map(([m, t]) => (
        <View key={m} style={styles.key}>
          <ShotMark mark={m} />
          <Text style={font.small}>{t}</Text>
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  strip: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center' },
  legend: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', columnGap: 16, rowGap: 4 },
  key: { flexDirection: 'row', alignItems: 'center', gap: 6 },
});

/** Marks for a session's shots in order. Not-a-shot is left out; can't tell and pending are both a dash. */
export function marksOf(shots: Array<{ final_outcome: string }>): Mark[] {
  return shots.filter((s) => s.final_outcome !== 'not_a_shot').map((s) => (s.final_outcome === 'made' ? 'made' : s.final_outcome === 'missed' ? 'missed' : 'open'));
}
