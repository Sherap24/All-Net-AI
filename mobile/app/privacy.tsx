import React from 'react';
import { Text, View } from 'react-native';
import { Screen } from '../src/components/ui';
import { colors, font, space } from '../src/theme';

const ITEMS: Array<[string, string]> = [
  ['Beta estimates', 'Made/missed calls, make % and form numbers are beta estimates from an AI model. They will sometimes be wrong. Shots the app is unsure about are marked "uncertain" instead of guessed.'],
  ['Your videos', 'Videos are uploaded to our server only to analyze them. The raw video is deleted after analysis, unless you opted in to help train the model. We keep the results (shot list, stats, short clips and thumbnails) so you can see your history.'],
  ['Training (optional)', 'If you turn on "Help improve the model", we keep your raw video and your corrections to retrain the model. You can turn it off anytime in Profile.'],
  ['Your account', 'You can delete your account anytime in Profile. That deletes your sessions, corrections and stored files.'],
  ['Age', 'You must be 13 or older to use the beta.'],
  ['Usage data', 'We record simple in-app events (like "upload finished") to improve the beta. No third-party analytics or ads.'],
  ['Pricing', 'Beta testers get Pro features free during the beta. A free plan with basic insights and session history will always exist.'],
];

export default function Privacy() {
  return (
    <Screen testID="screen-privacy" edges={['bottom']}>
      <Text style={[font.h1, { marginBottom: space.lg }]}>Privacy & beta terms</Text>
      {ITEMS.map(([h, b]) => (
        <View key={h} style={{ marginBottom: space.lg }}>
          <Text style={[font.h3, { color: colors.accent, marginBottom: 4 }]}>{h}</Text>
          <Text style={[font.body, { color: colors.textMuted, lineHeight: 22 }]}>{b}</Text>
        </View>
      ))}
    </Screen>
  );
}
