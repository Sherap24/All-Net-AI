import React from 'react';
import { StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import Svg, { Path } from 'react-native-svg';
import { colors, font } from '../../theme';
import { useCountUp } from './motion';
import { litTicks, ringTicks } from './ring';

const TICKS = 50;

/**
 * Today's ring: 50 ticks around the day's attempts. Lit ticks are the share of the goal reached, in volt, the
 * one place on the screen that uses it besides the main button. The number counts up and the ticks follow it.
 */
export function GoalRing({ attempts, goal, size: want, testID, numberTestID, onTick }: { attempts: number; goal: number; size?: number; testID?: string; numberTestID?: string; onTick?: (n: number) => void }) {
  const win = useWindowDimensions();
  // 228 on a phone, smaller on short screens so the streak row still shows above the buttons.
  const size = want ?? Math.round(Math.max(176, Math.min(228, win.height * 0.3)));
  const shown = useCountUp(attempts, { onStep: onTick });
  const lit = litTicks(shown, goal, TICKS);
  const ticks = ringTicks(size, TICKS);
  const on = ticks.slice(0, lit).join('');
  const off = ticks.slice(lit).join('');
  const big = Math.round((String(attempts).length > 3 ? 72 : 96) * Math.min(1, size / 228));
  return (
    <View
      style={{ width: size, height: size, alignSelf: 'center' }}
      testID={testID}
      accessible
      accessibilityRole="progressbar"
      accessibilityLabel={`${attempts} of ${goal} shots today${attempts >= goal ? ', ring closed' : ''}`}
      accessibilityValue={{ min: 0, max: goal, now: Math.min(attempts, goal) }}
    >
      <Svg width={size} height={size}>
        {off ? <Path d={off} stroke={colors.unlit} strokeWidth={4} strokeLinecap="round" /> : null}
        {on ? <Path d={on} stroke={colors.accent} strokeWidth={4} strokeLinecap="round" /> : null}
      </Svg>
      <View style={[StyleSheet.absoluteFill, styles.inner]} pointerEvents="none">
        <Text testID={numberTestID} style={[font.hero, { fontSize: big, lineHeight: big * 0.96 }]} maxFontSizeMultiplier={1}>
          {shown}
        </Text>
        <Text style={[font.small, { color: colors.textMuted }]} maxFontSizeMultiplier={1.3}>
          of {goal} shots
        </Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  inner: { alignItems: 'center', justifyContent: 'center', gap: 6 },
});
