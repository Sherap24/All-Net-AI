import React, { useState } from 'react';
import { Pressable, Text, View } from 'react-native';
import Svg, { Circle, Line, Polyline } from 'react-native-svg';
import { colors, font } from '../theme';

export interface RatePoint {
  label: string;
  made: number;
  judged: number;
}

/** Fewer judged shots than this and the point is drawn hollow: it could swing a lot. */
export const THIN = 20;

/**
 * Make rate over days, oldest to newest, with a dashed 50% line. Every point keeps its denominator: tap one and
 * the chip above says "Dec 24 · 48 of 81 judged · 59%". The newest point is selected first.
 */
export function LineChart({ points, testID, height = 150 }: { points: RatePoint[]; testID?: string; height?: number }) {
  const [width, setWidth] = useState(0);
  const pts = points.filter((p) => p.judged > 0);
  const [sel, setSel] = useState<number | null>(null);
  if (pts.length === 0) return <Text style={font.small} testID={testID}>Finish a session with judged shots to start your line.</Text>;
  const pct = (p: RatePoint) => (100 * p.made) / p.judged;
  const left = 36;
  const pad = 12;
  const lo = Math.min(40, Math.floor(Math.min(...pts.map(pct)) / 10) * 10);
  const hi = Math.max(60, Math.ceil(Math.max(...pts.map(pct)) / 10) * 10);
  const span = Math.max(1, hi - lo);
  const n = Math.max(1, pts.length - 1);
  const x = (i: number) => (pts.length === 1 ? (left + width) / 2 : left + pad + (i / n) * (width - left - pad * 2));
  const y = (v: number) => pad + (1 - (v - lo) / span) * (height - pad * 2);
  const at = sel ?? pts.length - 1;
  const cur = pts[at]!;
  const ticks = [hi, 50, lo].filter((v, i, a) => a.indexOf(v) === i);
  return (
    <View testID={testID}>
      <View style={{ flexDirection: 'row', marginBottom: 6 }}>
        <Text style={[font.small, { color: colors.text, backgroundColor: colors.surfaceAlt, paddingHorizontal: 10, paddingVertical: 4, borderRadius: 8 }]} testID="trends-tip">
          {cur.label} · {cur.made} of {cur.judged} judged · {Math.round(pct(cur))}%
        </Text>
      </View>
      <View
        onLayout={(e) => setWidth(e.nativeEvent.layout.width)}
        style={{ height }}
        accessible
        accessibilityLabel={`Make rate over ${pts.length} days. Latest ${pts[pts.length - 1]!.made} of ${pts[pts.length - 1]!.judged} judged, ${Math.round(pct(pts[pts.length - 1]!))}%.`}
      >
        {width > 0 ? (
          <Svg width={width} height={height}>
            {ticks.map((v) => (
              <Line key={v} x1={left} x2={width} y1={y(v)} y2={y(v)} stroke={v === 50 ? colors.outline : colors.border} strokeWidth={1} strokeDasharray={v === 50 ? [3, 4] : undefined} />
            ))}
            <Polyline points={pts.map((p, i) => `${x(i)},${y(pct(p))}`).join(' ')} fill="none" stroke={colors.textMuted} strokeWidth={1.8} strokeLinejoin="round" />
            {pts.map((p, i) => {
              const last = i === pts.length - 1;
              const thin = p.judged < THIN;
              return (
                <Circle
                  key={i}
                  cx={x(i)}
                  cy={y(pct(p))}
                  r={i === at ? 5.5 : 4}
                  fill={last ? colors.accent : thin ? colors.bg : colors.text}
                  stroke={last ? colors.accent : colors.text}
                  strokeWidth={thin ? 1.5 : 0}
                />
              );
            })}
          </Svg>
        ) : null}
        {width > 0
          ? ticks.map((v) => (
              <Text key={v} style={[font.tiny, { position: 'absolute', left: 0, top: y(v) - 8 }]} maxFontSizeMultiplier={1.2}>
                {v}%
              </Text>
            ))
          : null}
        {width > 0
          ? pts.map((p, i) => (
              <Pressable
                key={i}
                accessibilityRole="button"
                accessibilityLabel={`${p.label}, ${p.made} of ${p.judged} judged, ${Math.round(pct(p))}%`}
                onPress={() => setSel(i)}
                style={{ position: 'absolute', left: x(i) - 24, top: y(pct(p)) - 24, width: 48, height: 48 }}
              />
            ))
          : null}
      </View>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', paddingLeft: left, marginTop: 4 }}>
        <Text style={font.tiny}>{pts[0]!.label}</Text>
        {pts.length > 1 ? <Text style={font.tiny}>{pts[pts.length - 1]!.label}</Text> : null}
      </View>
    </View>
  );
}
