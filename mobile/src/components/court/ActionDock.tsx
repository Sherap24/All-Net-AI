import React from 'react';
import { Image, ImageSourcePropType, Pressable, StyleSheet, Text, View } from 'react-native';
import { colors, display } from '../../theme';

export interface DockAction {
  title: string;
  onPress: () => void;
  testID: string;
}

/** One square block: the next clip fused to the main action, with a quieter second choice under it. */
export function ActionDock({ still, primary, secondary }: { still?: { source: ImageSourcePropType; label: string } | null; primary: DockAction; secondary?: DockAction }) {
  return (
    <View style={styles.block}>
      {still ? (
        <Pressable onPress={primary.onPress} style={styles.still} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
          <Image source={still.source} style={[StyleSheet.absoluteFill, { width: '100%', height: '100%' }]} resizeMode="cover" />
          <Text style={styles.stillText} maxFontSizeMultiplier={1.2}>{still.label}</Text>
        </Pressable>
      ) : null}
      <View style={{ flex: 1, gap: 2 }}>
        <Pressable testID={primary.testID} accessibilityRole="button" accessibilityLabel={primary.title} onPress={primary.onPress} style={({ pressed }) => [styles.primary, pressed && { backgroundColor: colors.text }]}>
          <Text style={styles.primaryText} maxFontSizeMultiplier={1.4}>{primary.title}</Text>
        </Pressable>
        {secondary ? (
          <Pressable testID={secondary.testID} accessibilityRole="button" accessibilityLabel={secondary.title} onPress={secondary.onPress} style={({ pressed }) => [styles.secondary, pressed && { backgroundColor: colors.border }]}>
            <Text style={styles.secondaryText} maxFontSizeMultiplier={1.5}>{secondary.title}</Text>
          </Pressable>
        ) : null}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  block: { flexDirection: 'row', alignItems: 'stretch' },
  still: { width: 88, minHeight: 118, overflow: 'hidden', backgroundColor: colors.surface, justifyContent: 'flex-end' },
  stillText: { fontFamily: display.heavy, fontSize: 20, lineHeight: 24, color: colors.text, textTransform: 'uppercase', padding: 6, textShadowColor: colors.bg, textShadowRadius: 6 },
  primary: { flexGrow: 1, minHeight: 68, backgroundColor: colors.accent, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 12, paddingVertical: 8 },
  primaryText: { fontFamily: display.heavy, fontSize: 26, lineHeight: 30, color: colors.onAccent, textTransform: 'uppercase', textAlign: 'center' },
  secondary: { minHeight: 48, backgroundColor: colors.surfaceAlt, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 12, paddingVertical: 8 },
  secondaryText: { fontSize: 15, fontWeight: '600', color: colors.text, textAlign: 'center' },
});
