import { Ionicons } from '@expo/vector-icons';
import React from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import Svg, { Path } from 'react-native-svg';
import { colors, display } from '../../theme';

const REVIEW_IDS = { miss: 'review-missed', make: 'review-made', middle: 'review-skip' };

/**
 * The centre circle, split into the two calls: Miss on the left, Make on the right, and a
 * third answer in the middle. All three sit in one thumb's reach and are drawn as shapes, labels and icons, so
 * colour is never the only cue.
 */
export function CallPad({ radius: R, disabled, onMiss, onMake, onSkip, middle = { title: 'Skip', label: 'Skip for now' }, ids = REVIEW_IDS }: { radius: number; disabled: boolean; onMiss: () => void; onMake: () => void; onSkip: () => void; middle?: { title: string; label: string }; ids?: typeof REVIEW_IDS }) {
  const r = Math.max(R * 0.45, 56); // keeps Skip 48 high on small phones
  const g = 4;
  const w = R * 2;
  /** Small pads have a relatively big middle, so the words shrink to stay clear of it. */
  const word = Math.min(R * 0.21, (R - r) * 0.38);
  const quarter = (dir: -1 | 1) =>
    `M${R + dir * g} ${R - Math.sqrt(R * R - g * g)} A${R} ${R} 0 0 ${dir === 1 ? 1 : 0} ${R + dir * R} ${R} H${R + dir * r} A${r} ${r} 0 0 ${dir === 1 ? 0 : 1} ${R + dir * g} ${R - Math.sqrt(r * r - g * g)} Z`;
  const inner = r - 8;
  const side = (dir: -1 | 1, label: string, icon: 'close' | 'checkmark', testID: string, color: string, onPress: () => void) => (
    <Pressable
      testID={testID}
      accessibilityRole="button"
      accessibilityLabel={label}
      disabled={disabled}
      onPress={onPress}
      style={[styles.half, dir === -1 ? { left: 0 } : { right: 0 }, { width: R, height: R }]}
    >
      {({ pressed }) => (
        <>
          <Svg width={R} height={R} viewBox={`${dir === -1 ? 0 : R} 0 ${R} ${R}`}>
            <Path d={quarter(dir)} fill={pressed ? colors.text : color} />
          </Svg>
          <View style={[styles.label, dir === -1 ? { left: R * 0.1, right: R * 0.22 } : { right: R * 0.1, left: R * 0.22 }, { top: R * 0.34 }]} pointerEvents="none">
            <Ionicons name={icon} size={22} color={colors.onAccent} />
            <Text allowFontScaling={false} style={[styles.word, { fontSize: word, lineHeight: word * 1.19 }]}>{label}</Text>
          </View>
        </>
      )}
    </Pressable>
  );
  return (
    <View style={{ width: w, height: R }}>
      {side(-1, 'Miss', 'close', ids.miss, colors.missed, onMiss)}
      {side(1, 'Make', 'checkmark', ids.make, colors.made, onMake)}
      <Pressable
        testID={ids.middle}
        accessibilityRole="button"
        accessibilityLabel={middle.label}
        disabled={disabled}
        onPress={onSkip}
        style={({ pressed }) => [
          styles.skip,
          { left: R - inner, width: inner * 2, height: inner, borderTopLeftRadius: inner, borderTopRightRadius: inner },
          pressed && { backgroundColor: colors.surfaceAlt },
        ]}
      >
        <Text allowFontScaling={false} style={[styles.skipText, middle.title.length > 6 && { fontSize: 14 }]}>{middle.title}</Text>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  half: { position: 'absolute', top: 0 },
  label: { position: 'absolute', alignItems: 'center' },
  word: { fontFamily: display.heavy, color: colors.onAccent, textTransform: 'uppercase', includeFontPadding: false },
  skip: { position: 'absolute', bottom: 0, alignItems: 'center', justifyContent: 'center', borderWidth: 2, borderBottomWidth: 0, borderColor: colors.text, backgroundColor: colors.bg },
  skipText: { fontSize: 17, fontWeight: '700', color: colors.text, marginTop: 12 },
});
