import { Ionicons } from '@expo/vector-icons';
import React from 'react';
import { Animated, Pressable, StyleSheet, Text, View } from 'react-native';
import { colors, display, font, space, tnum } from '../../theme';
import type { IconName } from '../ui';
import { useEnter } from './motion';

/** Date over the screen title, with one 48 control on the right. */
export function ScreenHead({ over, title, right, testID }: { over?: string; title: string; right?: React.ReactNode; testID?: string }) {
  return (
    <View style={styles.head} testID={testID}>
      <View style={{ flex: 1 }}>
        {over ? <Text style={font.small} maxFontSizeMultiplier={1.3}>{over}</Text> : null}
        <Text style={font.title} accessibilityRole="header" maxFontSizeMultiplier={1.3}>{title}</Text>
      </View>
      {right}
    </View>
  );
}

/** Initials in a circle, the way to You. */
export function Avatar({ name, onPress, testID = 'home-profile' }: { name: string; onPress: () => void; testID?: string }) {
  const initials = name
    .replace(/@.*/, '')
    .split(/[\s._-]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]!.toUpperCase())
    .join('') || 'You';
  return (
    <Pressable testID={testID} accessibilityRole="button" accessibilityLabel="You: goal and settings" onPress={onPress} style={({ pressed }) => [styles.avatar, pressed && { transform: [{ scale: 0.97 }] }]}>
      <Text style={font.h3} maxFontSizeMultiplier={1.2}>{initials}</Text>
    </Pressable>
  );
}

/** A number with its word, and a line under it: "7 day streak / 4 more to tie your best". */
export function StatCell({ icon, accent, value, word, line, testID, index = 0 }: { icon: IconName; accent?: boolean; value: number | string; word: string; line: string; testID?: string; index?: number }) {
  const enter = useEnter(index, { delay: 200 });
  return (
    <Animated.View style={[styles.stat, enter]} testID={testID} accessible accessibilityLabel={`${value} ${word}. ${line}`}>
      <View style={styles.statTop}>
        <Ionicons name={icon} size={18} color={accent ? colors.accent : colors.text} style={{ alignSelf: 'center' }} />
        <Text style={[font.d3, tnum]} maxFontSizeMultiplier={1.2}>{value}</Text>
        <Text style={[font.h3, { flexShrink: 1 }]} maxFontSizeMultiplier={1.3}>{word}</Text>
      </View>
      <Text style={font.small} maxFontSizeMultiplier={1.3}>{line}</Text>
    </Animated.View>
  );
}

/** The last session as one row: when, how many judged went in, the % on the right. */
export function LastRow({ when, line, pct, onPress, testID, lineTestID }: { when: string; line: string; pct?: string; onPress?: () => void; testID?: string; lineTestID?: string }) {
  const body = (
    <>
      <View style={{ flex: 1, gap: 2 }}>
        <Text style={font.small} maxFontSizeMultiplier={1.3}>{when}</Text>
        <Text style={font.body} testID={lineTestID} maxFontSizeMultiplier={1.3}>{line}</Text>
      </View>
      {pct ? <Text style={styles.pct} maxFontSizeMultiplier={1.2}>{pct}</Text> : null}
      {onPress ? <Ionicons name="chevron-forward" size={18} color={colors.textMuted} /> : null}
    </>
  );
  if (!onPress) {
    return (
      <View testID={testID} style={styles.last}>
        {body}
      </View>
    );
  }
  return (
    <Pressable testID={testID} accessibilityRole="button" accessibilityLabel={`${when}. ${line}${pct ? `, ${pct}` : ''}`} onPress={onPress} style={({ pressed }) => [styles.last, pressed && { backgroundColor: colors.surface }]}>
      {body}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  head: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 72, paddingTop: 8 },
  avatar: { width: 48, height: 48, borderRadius: 24, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border },
  stat: { flex: 1, paddingTop: 14, borderTopWidth: 1, borderColor: colors.border, gap: 6 },
  statTop: { flexDirection: 'row', alignItems: 'baseline', gap: 8, flexWrap: 'wrap' },
  last: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 72, paddingVertical: 14, borderTopWidth: 1, borderBottomWidth: 1, borderColor: colors.border },
  pct: { fontFamily: display.num, fontSize: 26, lineHeight: 30, color: colors.text, ...tnum },
});
