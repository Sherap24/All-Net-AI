import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { colors, font, space } from '../theme';

export interface Bar {
  key: string;
  label: string;
  value: number | null; // 0..100
  sub?: string;
}

/** Lightweight View-based bar chart for make % per session (0..100 scale). */
export function BarChart({ bars, height = 160, testID }: { bars: Bar[]; height?: number; testID?: string }) {
  const avg = (() => {
    const v = bars.map((b) => b.value).filter((x): x is number => x != null);
    return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
  })();
  return (
    <View testID={testID} accessibilityLabel="Make percentage per session chart">
      <View style={[styles.plot, { height }]}>
        {[100, 50, 0].map((g) => (
          <View key={g} style={[styles.grid, { bottom: (g / 100) * height }]}>
            <Text style={styles.gridLabel}>{g}%</Text>
          </View>
        ))}
        {avg != null ? (
          <View style={[styles.avg, { bottom: (avg / 100) * height }]}>
            <Text style={styles.avgLabel}>avg {Math.round(avg)}%</Text>
          </View>
        ) : null}
        <View style={styles.bars}>
          {bars.map((b) => (
            <View key={b.key} style={styles.barCol} accessibilityLabel={`${b.label}: ${b.value == null ? 'no judged shots' : Math.round(b.value) + '%'}`}>
              {b.value == null ? (
                <View style={[styles.bar, styles.barEmpty, { height: 4 }]} />
              ) : (
                <View style={[styles.bar, { height: Math.max(3, (b.value / 100) * height) }]} />
              )}
            </View>
          ))}
        </View>
      </View>
      <View style={styles.labels}>
        {bars.map((b, i) => (
          <Text key={b.key} style={[font.tiny, styles.barLabel]} numberOfLines={1}>
            {bars.length <= 8 || i % Math.ceil(bars.length / 6) === 0 ? b.label : ''}
          </Text>
        ))}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  plot: { position: 'relative', marginLeft: 34 },
  grid: { position: 'absolute', left: 0, right: 0, height: 1, backgroundColor: colors.border },
  gridLabel: { position: 'absolute', left: -34, top: -7, fontSize: 10, color: colors.textFaint, width: 30, textAlign: 'right' },
  avg: { position: 'absolute', left: 0, right: 0, height: 0, borderTopWidth: 1, borderStyle: 'dashed', borderColor: colors.textMuted },
  avgLabel: { position: 'absolute', right: 0, top: -16, fontSize: 10, color: colors.textMuted },
  bars: { position: 'absolute', left: 0, right: 0, bottom: 0, top: 0, flexDirection: 'row', alignItems: 'flex-end', gap: 4 },
  barCol: { flex: 1, alignItems: 'center', justifyContent: 'flex-end', height: '100%' },
  bar: { width: '70%', maxWidth: 28, backgroundColor: colors.accent, borderTopLeftRadius: 4, borderTopRightRadius: 4 },
  barEmpty: { backgroundColor: colors.surfaceAlt },
  labels: { flexDirection: 'row', marginLeft: 34, marginTop: space.xs, gap: 4 },
  barLabel: { flex: 1, textAlign: 'center' },
});
