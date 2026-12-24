import React, { useState } from 'react';
import { Text, View } from 'react-native';
import Svg, { Circle, Line, Polyline } from 'react-native-svg';
import { colors, font } from '../theme';

/** Make % over sessions, oldest to newest. Points with no judged shots are skipped. */
export function LineChart({ values, testID, height = 130 }: { values: Array<number | null>; testID?: string; height?: number }) {
  const [width, setWidth] = useState(0);
  const pts = values.map((v, i) => ({ v, i })).filter((p): p is { v: number; i: number } => p.v != null && isFinite(p.v));
  if (pts.length === 0) return <Text style={font.small}>Finish a session with judged shots to start your line.</Text>;
  const pad = 12;
  const min = Math.max(0, Math.floor((Math.min(...pts.map((p) => p.v)) - 5) / 10) * 10);
  const max = Math.min(100, Math.ceil((Math.max(...pts.map((p) => p.v)) + 5) / 10) * 10);
  const span = Math.max(1, max - min);
  const n = Math.max(1, values.length - 1);
  const x = (i: number) => (values.length === 1 ? width / 2 : pad + (i / n) * (width - pad * 2));
  const y = (v: number) => pad + (1 - (v - min) / span) * (height - pad * 2);
  const last = pts[pts.length - 1];
  const mid = (min + max) / 2;
  return (
    <View testID={testID} onLayout={(e) => setWidth(e.nativeEvent.layout.width)} style={{ height }} accessible accessibilityLabel={`Make rate over ${pts.length} sessions, latest ${Math.round(last.v)}%`}>
      {width > 0 ? (
        <Svg width={width} height={height}>
          <Line x1={0} x2={width} y1={y(mid)} y2={y(mid)} stroke={colors.border} strokeWidth={1} />
          <Line x1={0} x2={width} y1={y(max)} y2={y(max)} stroke={colors.border} strokeWidth={1} />
          <Polyline points={pts.map((p) => `${x(p.i)},${y(p.v)}`).join(' ')} fill="none" stroke={colors.text} strokeWidth={5} strokeLinejoin="round" strokeLinecap="round" />
          <Circle cx={x(last.i)} cy={y(last.v)} r={8} fill={colors.accent} stroke={colors.bg} strokeWidth={3} />
        </Svg>
      ) : null}
      <Text style={[font.tiny, { position: 'absolute', right: 0, top: y(max) + 2 }]}>{max}%</Text>
      <Text style={[font.tiny, { position: 'absolute', right: 0, top: y(mid) + 2 }]}>{Math.round(mid)}%</Text>
    </View>
  );
}
