import React from 'react';
import { View } from 'react-native';
import Svg, { Circle, G, Line, Path } from 'react-native-svg';
import { colors } from '../../theme';

const FELT = '#1D2733';
const THREAD = '#E9E4D6';

/**
 * A private patch for one session. Its edge has one stitch per shot the player had to call, and
 * the seam closes when the last one is called. It says nothing about how many went in.
 */
export function SeamPatch({ stitches, sewn, size = 132 }: { stitches: number; sewn: number; size?: number }) {
  const n = Math.max(1, stitches);
  const shown = Math.min(n, 60);
  const done = Math.round((Math.min(sewn, n) / n) * shown);
  return (
    <View accessible accessibilityRole="image" accessibilityLabel={sewn >= n ? 'Session patch, finished' : `Session patch, ${sewn} of ${n} stitches sewn`} testID="recap-patch">
      <Svg width={size} height={size} viewBox="-70 -70 140 140">
        <Circle r={62} fill={FELT} />
        <Circle r={62} fill="none" stroke="#111820" strokeWidth={2} />
        <Circle r={47} fill="#B9602A" />
        <G stroke="#3A1B0B" strokeWidth={6} fill="none">
          <Path d="M-47 0H47M0 -47V47M-33 -33Q-6 0 -33 33M33 -33Q6 0 33 33" />
        </G>
        {/* Running stitch along the ball's seams. */}
        <G stroke={THREAD} strokeWidth={2} strokeDasharray={[5, 4]} strokeLinecap="round" fill="none">
          <Path d="M-44 0H44M0 -44V44M-31 -31Q-5 0 -31 31M31 -31Q5 0 31 31" />
        </G>
        {Array.from({ length: shown }, (_, i) => {
          const a = (i / shown) * 360;
          const on = i < done;
          return <Line key={i} x1={0} y1={-65} x2={2.5} y2={-54} transform={`rotate(${a})`} stroke={on ? colors.accent : '#6B7480'} strokeOpacity={on ? 1 : 0.55} strokeWidth={on ? Math.max(2.5, 4.5 - shown / 20) : 1.5} strokeLinecap="round" />;
        })}
      </Svg>
    </View>
  );
}
