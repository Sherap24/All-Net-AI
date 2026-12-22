import { router } from 'expo-router';
import React from 'react';
import { Text } from 'react-native';
import { colors, font, space } from '../../theme';
import { Button, Loading, Screen } from '../ui';

/** While a video loads, and when it turns out to be gone. */
export function Missing({ gone }: { gone: boolean }) {
  if (!gone) return <Screen testID="film-loading"><Loading /></Screen>;
  return (
    <Screen testID="film-missing" contentStyle={{ paddingTop: space.xxl * 2 }}>
      <Text style={font.h1}>Video not found</Text>
      <Text style={[font.body, { color: colors.textMuted, marginVertical: space.lg }]}>It is not on this phone any more.</Text>
      <Button testID="film-missing-back" title="Your videos" onPress={() => router.dismissTo('/film')} />
    </Screen>
  );
}
