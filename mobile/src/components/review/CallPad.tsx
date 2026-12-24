import { Ionicons } from '@expo/vector-icons';
import React from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { colors, font, text } from '../../theme';

const REVIEW_IDS = { miss: 'review-missed', make: 'review-made', middle: 'review-skip' };

/**
 * Miss and Make as two equal buttons, 72 tall, with no accent on either so the screen never nudges a call. A third,
 * quieter answer sits under them as text, between two optional slots (such as previous and next shot).
 */
export function CallPad({
  disabled,
  onMiss,
  onMake,
  onSkip,
  middle = { title: 'Skip', label: 'Skip for now' },
  ids = REVIEW_IDS,
  left,
  right,
}: {
  /** Kept for older call sites; the buttons size to the screen. */
  radius?: number;
  disabled: boolean;
  onMiss: () => void;
  onMake: () => void;
  onSkip: () => void;
  middle?: { title: string; label: string };
  ids?: typeof REVIEW_IDS;
  left?: React.ReactNode;
  right?: React.ReactNode;
}) {
  const button = (title: string, icon: 'close' | 'checkmark', testID: string, onPress: () => void) => (
    <Pressable
      testID={testID}
      accessibilityRole="button"
      accessibilityLabel={title}
      accessibilityState={{ disabled }}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [styles.call, pressed && { transform: [{ scale: 0.97 }], backgroundColor: colors.surfaceAlt }]}
    >
      <Ionicons name={icon} size={24} color={colors.text} />
      <Text style={styles.callText} maxFontSizeMultiplier={1.15}>{title}</Text>
    </Pressable>
  );
  return (
    <View style={{ width: '100%', paddingHorizontal: 20 }}>
      <View style={styles.row}>
        {button('Miss', 'close', ids.miss, onMiss)}
        {button('Make', 'checkmark', ids.make, onMake)}
      </View>
      <View style={styles.texts}>
        <View style={styles.slot}>{left}</View>
        <Pressable testID={ids.middle} accessibilityRole="button" accessibilityLabel={middle.label} disabled={disabled} onPress={onSkip} style={({ pressed }) => [styles.middle, pressed && { opacity: 0.45 }]}>
          <Text style={styles.middleText} maxFontSizeMultiplier={1.3}>{middle.title}</Text>
        </Pressable>
        <View style={[styles.slot, { alignItems: 'flex-end' }]}>{right}</View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', gap: 12 },
  call: { flex: 1, minHeight: 72, borderRadius: 16, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 12, backgroundColor: colors.surface, borderWidth: 1.5, borderColor: colors.outline },
  callText: { fontFamily: text.semibold, fontSize: 20, color: colors.text },
  texts: { flexDirection: 'row', alignItems: 'center', marginTop: 8 },
  slot: { flex: 1 },
  middle: { minHeight: 48, paddingHorizontal: 12, alignItems: 'center', justifyContent: 'center' },
  middleText: { ...font.body, fontFamily: text.medium, color: colors.textMuted },
});
