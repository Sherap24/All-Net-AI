import React from 'react';
import { StyleSheet, Text } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { colors, font } from '../theme';

/** Above every screen of the web demo, so no number in it can be taken for a real result. */
export function DemoBar() {
  return (
    <SafeAreaView edges={['top', 'left', 'right']} style={styles.bar} testID="demo-bar">
      <Text style={[font.small, styles.text]} maxFontSizeMultiplier={1.3}>Demo with made-up data. No video is analyzed.</Text>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  bar: { backgroundColor: colors.surface, borderBottomWidth: 1, borderColor: colors.border },
  text: { color: colors.text, textAlign: 'center', paddingVertical: 6, paddingHorizontal: 12 },
});
