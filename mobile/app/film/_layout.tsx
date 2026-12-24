import { Stack } from 'expo-router';
import React from 'react';
import { colors } from '../../src/theme';

export const unstable_settings = { initialRouteName: 'index' };

/** The player's own videos. They stay on this phone, so this works without an account or a server. */
export default function FilmLayout() {
  return <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.bg } }} />;
}
