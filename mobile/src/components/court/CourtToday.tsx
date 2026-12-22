import React, { useEffect, useRef, useState } from 'react';
import { AccessibilityInfo, Animated, Easing, Image, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import Svg, { Circle, G, Path } from 'react-native-svg';
import { colors, display, space } from '../../theme';
import { PaintNumber } from '../PaintNumber';
import { goalFraction, shotArc, splitQuad, toPath } from './arc';

const COURT = require('../../../assets/court/park.jpg');
// Measured on the picture: the rim's position, and where the painted floor turns plain.
const RIM = { x: 0.787, y: 0.507 };
const POOL_END = 0.9;
// Advance widths of the stencil digits 0 to 9, in font sizes. The 4 is the solid one PaintNumber swaps in.
const DIGIT_WIDTH = [0.525, 0.289, 0.505, 0.509, 0.533, 0.526, 0.517, 0.489, 0.519, 0.517];
const TIGHT = 0.018;
/** Where the first digit's paint starts, on a 390 wide screen. */
const INK_LEFT = 12;

/** Ball that has travelled `value` of the way to the rim, with its painted trail. */
function Arc({ width, imageTop, imageHeight, value }: { width: number; imageTop: number; imageHeight: number; value: number }) {
  const [t, setT] = useState(0);
  const anim = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    let live = true;
    const id = anim.addListener((e) => setT(e.value));
    AccessibilityInfo.isReduceMotionEnabled()
      .catch(() => true)
      .then((still) => {
        if (!live) return;
        if (still) anim.setValue(value);
        else Animated.timing(anim, { toValue: value, duration: 900, easing: Easing.out(Easing.cubic), useNativeDriver: false }).start();
      });
    return () => {
      live = false;
      anim.removeListener(id);
    };
  }, [anim, value]);

  const s = width / 390;
  const rim = { x: RIM.x * width, y: imageTop + RIM.y * imageHeight - 3 * s };
  const quad = shotArc(-12 * s, { x: 204 * s, y: rim.y - 58 * s }, rim);
  const [done, todo] = splitQuad(quad, t);
  const ball = done[2];
  return (
    <Svg width="100%" height="100%" style={StyleSheet.absoluteFill} pointerEvents="none">
      <Path d={toPath(todo)} stroke={colors.onSky} strokeOpacity={0.6} strokeWidth={3 * s} strokeDasharray={[2 * s, 9 * s]} strokeLinecap="round" fill="none" />
      {t > 0 ? (
        <>
          <Path d={toPath(done)} stroke={colors.text} strokeWidth={13 * s} fill="none" />
          {/* Worn paint: thin broken scratches in the sky colour. */}
          <Path d={toPath(done)} stroke={colors.sky} strokeOpacity={0.55} strokeWidth={1.4 * s} strokeDasharray={[7, 19, 2, 31, 12, 23]} fill="none" />
          <G y={3.6 * s}><Path d={toPath(done)} stroke={colors.sky} strokeOpacity={0.5} strokeWidth={1.8 * s} strokeDasharray={[3, 27, 9, 14, 1, 38]} fill="none" /></G>
          <G y={-4.2 * s}><Path d={toPath(done)} stroke={colors.sky} strokeOpacity={0.5} strokeWidth={1.6 * s} strokeDasharray={[5, 33, 2, 17, 11, 29]} fill="none" /></G>
        </>
      ) : null}
      {value < 1 || t < 1 ? <Ball x={Math.max(ball.x, 14 * s)} y={t === 0 ? ball.y - 20 * s : ball.y} r={13 * s} /> : null}
    </Svg>
  );
}

function Ball({ x, y, r }: { x: number; y: number; r: number }) {
  return (
    <G x={x} y={y}>
      <Circle r={r + 2.5} fill={colors.onSky} />
      <Circle r={r} fill="#C4491D" />
      <Path
        d={`M${-r} 0H${r}M0 ${-r}V${r}M${-r * 0.68} ${-r * 0.73}Q0 0 ${-r * 0.68} ${r * 0.73}M${r * 0.68} ${-r * 0.73}Q0 0 ${r * 0.68} ${r * 0.73}`}
        stroke={colors.onSky}
        strokeWidth={r * 0.12}
        fill="none"
      />
    </G>
  );
}

/**
 * The neighbourhood court that opens Today: the day's attempts as a stencilled number in the sky, and an arc that
 * carries the ball toward the rim as the count nears the goal.
 */
export function CourtToday({
  attempts,
  goal,
  left,
  right,
  summary,
  detail,
  reserve = 0,
  goalTestID,
  children,
}: {
  attempts: number;
  goal: number;
  left: React.ReactNode;
  right?: React.ReactNode;
  /** "60% on 20 judged", or what to do when nothing is judged. */
  summary: string;
  detail?: string;
  /** Height of anything fixed below this view, such as the tab bar. */
  reserve?: number;
  goalTestID?: string;
  children: React.ReactNode;
}) {
  const win = useWindowDimensions();
  const insets = useSafeAreaInsets();
  // Phone on its side: the court keeps the left half and the buttons move to the right.
  const wide = win.width > win.height && win.height < 560;
  const width = wide ? win.width * 0.52 : Math.min(win.width, 520);
  const s = width / 390;
  const height = wide ? Math.max(300, win.height - reserve) : Math.max(Math.min(620 * s, 700), Math.min(win.height - reserve, 900));
  // Two lines of header text grow with the system font size (capped at 1.3 where they are set).
  const headerH = 52 + 50 * Math.max(0, Math.min(win.fontScale, 1.3) - 1);
  const [dockH, setDockH] = useState(190);
  const imageHeight = (width * 16) / 9;
  const imageRest = height - dockH - 4 - POOL_END * imageHeight;
  // On short phones, slide the court down behind the buttons so the number keeps its size.
  const short = 200 * s - (imageRest + RIM.y * imageHeight - 76 * s - insets.top - headerH);
  const imageTop = wide ? height * 0.74 - RIM.y * imageHeight : imageRest + Math.max(0, Math.min(short, 110 * s));

  const digits = String(attempts);
  const rimY = imageTop + RIM.y * imageHeight;
  const headerBottom = insets.top + headerH;
  // Digits fill the space between the header and the top of the arc.
  const room = rimY - 76 * s - headerBottom;
  // Width of the number in font sizes, so the last digit never runs into "of 50" and the first is never cut off.
  const across = [...digits].reduce((w, d) => w + DIGIT_WIDTH[Number(d)] - TIGHT, 0);
  const byWidth = Math.min(330, (goal > 99 ? 250 : 270) / across);
  // The stencil digits are 0.81 of the font size high and start 0.235 below the top of their line.
  const size = Math.max(104, Math.min(byWidth * s, room / 0.93));
  const numeralTop = headerBottom + Math.max(0, (room - size * 0.81) / 2) - size * 0.235;

  return (
    <View style={{ width: wide ? win.width : width, height, overflow: 'hidden', alignSelf: 'center', backgroundColor: wide ? colors.bg : colors.sky }}>
      {/* Sky above the picture, floor below it. */}
      <View style={{ position: 'absolute', width, top: 0, height: imageTop + 1, backgroundColor: colors.sky }} />
      <View style={{ position: 'absolute', width, top: imageTop + imageHeight - 1, bottom: 0, backgroundColor: colors.bg }} />
      <Image source={COURT} style={{ position: 'absolute', width, height: imageHeight, top: imageTop }} accessible={false} />
      <View testID={goalTestID} accessible accessibilityLabel={`${attempts} of ${goal} shots today`} style={StyleSheet.absoluteFill} pointerEvents="none">
        <PaintNumber testID="today-attempts" style={[styles.numeral, { fontSize: size, lineHeight: size * 1.2, top: numeralTop, left: INK_LEFT * s - 0.03 * size, letterSpacing: -size * TIGHT }]}>
          {digits}
        </PaintNumber>
        <Text allowFontScaling={false} style={[styles.of, { fontSize: 40 * s, lineHeight: 48 * s, left: INK_LEFT * s + (across - 0.03) * size + 10 * s, top: numeralTop + size * 1.045 - 42 * s }]}>of {goal}</Text>
      </View>
      <Arc width={width} imageTop={imageTop} imageHeight={imageHeight} value={goalFraction(attempts, goal)} />
      <View style={[styles.header, { top: insets.top + 4, left: insets.left, right: wide ? win.width - width : insets.right }]}>
        <View style={{ flex: 1 }}>{left}</View>
        {right}
      </View>
      <View style={[styles.dock, wide && { left: width, right: insets.right }, !reserve && { paddingBottom: insets.bottom + 14 }]} onLayout={(e) => setDockH(e.nativeEvent.layout.height)}>
        <View style={[styles.plate, !wide && short > 0 && styles.plateDark]}>
          <Text style={styles.summary} testID="today-judged" maxFontSizeMultiplier={1.5}>{summary}</Text>
          {detail ? <Text style={styles.detail} testID="today-detail" maxFontSizeMultiplier={1.5}>{detail}</Text> : null}
        </View>
        {children}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  numeral: { position: 'absolute', color: colors.onSky },
  of: { position: 'absolute', fontFamily: display.heavy, color: colors.onSky, textTransform: 'uppercase', includeFontPadding: false },
  header: { position: 'absolute', left: 0, right: 0, minHeight: 48, paddingHorizontal: 20, flexDirection: 'row', alignItems: 'center', gap: space.md },
  dock: { position: 'absolute', left: 0, right: 0, bottom: 0, paddingHorizontal: 20, paddingBottom: 14 },
  plate: { paddingTop: 10, paddingBottom: 12 },
  /** On short phones the text lands on the painted lines, so it gets plain floor behind it. */
  plateDark: { backgroundColor: 'rgba(23,57,127,0.94)', marginHorizontal: -20, paddingHorizontal: 20 },
  summary: { color: colors.text, fontSize: 17, fontWeight: '700' },
  detail: { color: colors.textMuted, fontSize: 14, marginTop: 2 },
});
