import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import Svg, { G, Line, Path, Rect } from 'react-native-svg';
import { colors } from '../theme';

/** Room above the tallest building for its water tower. */
const TOWER = 34;

/** Lit or dark, always the same for the same window. */
const lit = (day: number, row: number, col: number) => (day * 7 + row * 5 + col * 11 + row * col * 3) % 5 < 2;

/** One building a day, as tall as the shots taken. A day that reached the goal gets a water tower. */
export function Skyline({ days, goal, width, height = 190, testID }: { days: Array<{ date: Date; shots: number }>; goal: number; width: number; height?: number; testID?: string }) {
  const lot = width / days.length;
  const w = lot - 1;
  const top = Math.max(goal * 1.25, ...days.map((d) => d.shots));
  const perShot = (height - TOWER) / top;
  const goalY = height - goal * perShot;
  const cols = Math.max(2, Math.floor((w - 3) / 7));
  const inset = (w - (cols * 7 - 3.4)) / 2;
  const hits = days.filter((d) => d.shots >= goal).length;
  return (
    <View testID={testID} accessible accessibilityRole="image" accessibilityLabel={`Shots per day over the last ${days.length} days. ${hits} ${hits === 1 ? 'day' : 'days'} reached the goal of ${goal}.`}>
      <Svg width={width} height={height}>
        {days.map(({ shots }, i) => {
          const x = i * lot;
          if (!shots) return <Rect key={i} x={x} y={height - 4} width={w} height={4} fill={colors.lot} />;
          const hit = shots >= goal;
          const h = Math.max(8, shots * perShot);
          const y = height - h;
          const mid = x + w / 2;
          const floors = Math.floor((h - 6) / 15);
          return (
            <G key={i}>
              <Path d={`M${x} ${height}V${y}h-1.5v-5h${w + 3}v5h-1.5V${height}z`} fill={hit ? colors.brick : colors.brickFar} />
              {Array.from({ length: floors * cols }, (_, k) => {
                const row = Math.floor(k / cols);
                const col = k % cols;
                return <Rect key={k} x={x + inset + col * 7} y={y + 6 + row * 15} width={3.6} height={8} fill={lit(i, row, col) ? colors.windowLit : colors.windowDark} />;
              })}
              {hit ? (
                <>
                  <Path d={`M${mid - 7} ${y - 16}v-9l7-7 7 7v9z`} fill={colors.onSky} />
                  <Path d={`M${mid - 5} ${y - 17}l-1.5 12M${mid + 5} ${y - 17}l1.5 12M${mid} ${y - 17}v12`} stroke={colors.onSky} strokeWidth={1.8} />
                </>
              ) : null}
            </G>
          );
        })}
        <Line x1={0} x2={width} y1={goalY} y2={goalY} stroke={colors.onSky} strokeWidth={2} strokeDasharray={[2, 6]} strokeLinecap="round" />
      </Svg>
      <View style={styles.names}>
        {days.map(({ date }, i) => (
          <Text key={i} maxFontSizeMultiplier={1.2} style={[styles.name, { width: lot }, i === days.length - 1 && { color: colors.text, fontWeight: '800' }]}>
            {'SMTWTFS'[date.getDay()]}
          </Text>
        ))}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  names: { flexDirection: 'row', backgroundColor: colors.bg, paddingTop: 8 },
  name: { textAlign: 'center', fontSize: 12, fontWeight: '600', color: colors.textMuted },
});
