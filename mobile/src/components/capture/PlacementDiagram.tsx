import React from 'react';
import { View } from 'react-native';
import Svg, { Circle, G, Line, Path, Rect } from 'react-native-svg';
import { colors } from '../../theme';

/**
 * Where the phone goes: on a bag at the side of the court, looking across it, with the player
 * and the rim both inside the picture. Volt marks what the camera sees.
 */
export function PlacementDiagram() {
  const line = colors.textFaint;
  return (
    <View
      accessible
      accessibilityRole="image"
      accessibilityLabel="Diagram: the phone leans on a bag at the side of the court. The player and the rim are both in its picture."
      testID="placement-diagram"
      style={{ width: '100%', maxWidth: 440, alignSelf: 'center', aspectRatio: 340 / 232 }}
    >
      <Svg width="100%" height="100%" viewBox="0 0 340 232">
        {/* What the camera sees */}
        <Path d="M170 196 L24 142 H316 Z" fill={colors.accentDim} />
        <Rect x={24} y={8} width={292} height={134} fill={colors.surface} />
        {/* Court */}
        <Line x1={24} y1={126} x2={316} y2={126} stroke={colors.border} strokeWidth={2} />
        {/* Hoop, seen from the side */}
        <Line x1={284} y1={126} x2={284} y2={46} stroke={line} strokeWidth={4} />
        <Line x1={284} y1={58} x2={270} y2={58} stroke={line} strokeWidth={4} />
        <Line x1={268} y1={34} x2={268} y2={66} stroke={colors.text} strokeWidth={4} strokeLinecap="round" />
        <Line x1={242} y1={60} x2={266} y2={60} stroke={colors.text} strokeWidth={4} strokeLinecap="round" />
        <Path d="M244 63 L248 80 H258 L263 63 M249 63 L257 80 M257 63 L249 80" stroke={line} strokeWidth={1.5} fill="none" />
        {/* Shot */}
        <Path d="M104 50 C138 10 218 6 252 48" stroke={line} strokeWidth={2} strokeDasharray="2 7" strokeLinecap="round" fill="none" />
        {/* Player, arms up on the release */}
        <G stroke={colors.text} strokeWidth={9} strokeLinecap="round" strokeLinejoin="round" fill="none">
          <Path d="M78 74 L77 96" strokeWidth={13} />
          <Path d="M74 98 L70 111 L68 123" />
          <Path d="M80 98 L84 111 L82 123" />
          <Path d="M79 72 L90 64 L95 52" strokeWidth={7} />
        </G>
        <Circle cx={78} cy={56} r={8} fill={colors.text} />
        <Circle cx={101} cy={44} r={7} fill="none" stroke={colors.text} strokeWidth={3} />
        {/* Picture edges */}
        <Path
          d="M24 30 V8 H46 M294 8 H316 V30 M316 120 V142 H294 M46 142 H24 V120"
          stroke={colors.accent}
          strokeWidth={4}
          strokeLinecap="round"
          strokeLinejoin="round"
          fill="none"
        />
        {/* Phone leaning on a gym bag */}
        <Path d="M150 202 C150 184 190 184 190 202" stroke={line} strokeWidth={4} fill="none" />
        <Rect x={122} y={200} width={96} height={30} rx={13} fill={colors.surfaceAlt} stroke={line} strokeWidth={2} />
        <Line x1={142} y1={201} x2={142} y2={229} stroke={line} strokeWidth={2} />
        <Line x1={198} y1={201} x2={198} y2={229} stroke={line} strokeWidth={2} />
        <Rect x={147} y={179} width={46} height={26} rx={4} fill={colors.bg} stroke={colors.text} strokeWidth={3} />
        <Circle cx={184} cy={187} r={3} fill={colors.accent} />
      </Svg>
    </View>
  );
}
