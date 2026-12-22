import { Ionicons } from '@expo/vector-icons';
import { router } from 'expo-router';
import React from 'react';
import { Pressable } from 'react-native';
import { FilmHome } from '../../src/components/film/FilmHome';
import { Screen } from '../../src/components/ui';
import { colors } from '../../src/theme';

export default function Films() {
  return (
    <Screen testID="screen-films" edges={['top', 'bottom']}>
      <Pressable
        testID="films-close"
        accessibilityRole="button"
        accessibilityLabel="Go back"
        onPress={() => (router.canGoBack() ? router.back() : router.replace('/'))}
        style={{ width: 48, height: 48, marginLeft: -12, justifyContent: 'center', alignItems: 'center' }}
      >
        <Ionicons name="chevron-back" size={26} color={colors.text} />
      </Pressable>
      <FilmHome />
    </Screen>
  );
}
