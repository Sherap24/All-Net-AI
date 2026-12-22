import { Stack } from 'expo-router';
import React from 'react';
import { colors } from '../../src/theme';

export const unstable_settings = { initialRouteName: 'index' };

/** The sample workout. No account, no server, no network, and nothing here reaches the player's own stats. */
export default function SampleLayout() {
  return <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.bg } }} />;
}
