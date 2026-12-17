import { Ionicons } from '@expo/vector-icons';
import React from 'react';
import { Text, View } from 'react-native';
import { colors, font, space } from '../theme';
import { Card, IconName } from './ui';

const TIPS: Array<{ icon: IconName; text: string }> = [
  { icon: 'phone-portrait-outline', text: 'Fix the camera (tripod, bag, fence). No hand-held filming.' },
  { icon: 'body-outline', text: 'Keep the whole shooter AND the rim in frame the entire time.' },
  { icon: 'swap-horizontal-outline', text: 'Landscape or portrait are both fine.' },
  { icon: 'sunny-outline', text: 'Good, even light. Avoid filming straight into the sun.' },
  { icon: 'basketball-outline', text: 'Aim for 40+ shots for useful insights.' },
];

export function SetupTips({ title = 'Camera setup tips', testID = 'setup-tips' }: { title?: string; testID?: string }) {
  return (
    <Card testID={testID}>
      <Text style={[font.h3, { marginBottom: space.sm }]}>{title}</Text>
      {TIPS.map((t) => (
        <View key={t.text} style={{ flexDirection: 'row', gap: space.sm, paddingVertical: 5, alignItems: 'flex-start' }}>
          <Ionicons name={t.icon} size={18} color={colors.accent} style={{ marginTop: 1 }} />
          <Text style={[font.body, { flex: 1, color: colors.textMuted }]}>{t.text}</Text>
        </View>
      ))}
    </Card>
  );
}
