import { Ionicons } from '@expo/vector-icons';
import React from 'react';
import { Pressable, StyleSheet, Text } from 'react-native';
import Svg, { Defs, LinearGradient, Path, Rect, Stop } from 'react-native-svg';
import { colors, text } from '../../theme';
import type { IconName } from '../ui';

export function IconButton({ testID, icon, label, onPress, disabled, big }: { testID: string; icon: IconName; label: string; onPress: () => void; disabled?: boolean; big?: boolean }) {
  return (
    <Pressable
      testID={testID}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: !!disabled }}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [styles.icon, big && styles.big, (pressed || disabled) && { opacity: 0.35 }]}
    >
      <Ionicons name={icon} size={big ? 28 : 24} color={big ? colors.bg : colors.text} />
    </Pressable>
  );
}

/** A small control that sits on the picture. */
export function Pill({ testID, icon, label, on, bare, onPress }: { testID: string; icon: IconName; label: string; on?: boolean; /** Only the icon. */ bare?: boolean; onPress: () => void }) {
  return (
    <Pressable testID={testID} accessibilityRole="button" accessibilityLabel={label} onPress={onPress} style={[styles.pill, on && { backgroundColor: colors.text }]}>
      <Ionicons name={icon} size={18} color={on ? colors.bg : colors.text} />
      {bare ? null : <Text style={{ color: on ? colors.bg : colors.text, fontFamily: text.semibold, fontSize: 14 }} maxFontSizeMultiplier={1.3}>{label}</Text>}
    </Pressable>
  );
}

export function TextButton({ testID, title, onPress }: { testID: string; title: string; onPress: () => void }) {
  return (
    <Pressable testID={testID} accessibilityRole="button" onPress={onPress} style={({ pressed }) => [styles.text, pressed && { opacity: 0.45 }]}>
      <Text style={styles.link} maxFontSizeMultiplier={1.3}>{title}</Text>
    </Pressable>
  );
}

/** The corner folded over on a shot whose call the player changed. Its parent says so in words. */
export function ChangedMark() {
  return (
    <Svg width={11} height={11} viewBox="0 0 11 11" style={{ position: 'absolute', top: 0, right: 0 }} pointerEvents="none" testID="changed-mark">
      <Path d="M0 0 H11 V11 Z" fill={colors.text} />
    </Svg>
  );
}

/** Darkens the edge of a picture so words on it stay readable. */
export function Scrim({ edge, height }: { edge: 'top' | 'bottom'; height: number }) {
  return (
    <Svg style={[{ position: 'absolute', left: 0, right: 0 }, edge === 'top' ? { top: 0 } : { bottom: 0 }]} width="100%" height={height} pointerEvents="none">
      <Defs>
        <LinearGradient id={`scrim-${edge}`} x1="0" y1={edge === 'top' ? '0' : '1'} x2="0" y2={edge === 'top' ? '1' : '0'}>
          <Stop offset="0" stopColor={colors.film} stopOpacity="0.9" />
          <Stop offset="0.5" stopColor={colors.film} stopOpacity="0.6" />
          <Stop offset="1" stopColor={colors.film} stopOpacity="0" />
        </LinearGradient>
      </Defs>
      <Rect width="100%" height={height} fill={`url(#scrim-${edge})`} />
    </Svg>
  );
}

const styles = StyleSheet.create({
  icon: { width: 48, height: 48, alignItems: 'center', justifyContent: 'center' },
  big: { width: 56, height: 56, borderRadius: 28, backgroundColor: colors.text },
  pill: { minHeight: 48, paddingHorizontal: 14, borderRadius: 24, flexDirection: 'row', alignItems: 'center', gap: 6, backgroundColor: 'rgba(15,31,71,0.86)' },
  text: { minHeight: 48, minWidth: 48, paddingHorizontal: 8, justifyContent: 'center', alignItems: 'center' },
  link: { fontSize: 15, fontFamily: text.semibold, color: colors.text, textDecorationLine: 'underline' },
});
