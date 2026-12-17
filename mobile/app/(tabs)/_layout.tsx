import { Ionicons } from '@expo/vector-icons';
import { Tabs } from 'expo-router';
import React from 'react';
import type { ColorValue } from 'react-native';
import { colors } from '../../src/theme';

type IconName = React.ComponentProps<typeof Ionicons>['name'];
const icon = (name: IconName) =>
  function TabIcon({ color, size }: { color: ColorValue; size: number }) {
    return <Ionicons name={name} color={color as string} size={size} />;
  };

export default function TabsLayout() {
  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: colors.accent,
        tabBarInactiveTintColor: colors.textFaint,
        tabBarStyle: { backgroundColor: colors.surface, borderTopColor: colors.border },
        sceneStyle: { backgroundColor: colors.bg },
      }}
    >
      <Tabs.Screen name="index" options={{ title: 'Sessions', tabBarIcon: icon('basketball'), tabBarButtonTestID: 'tab-home' }} />
      <Tabs.Screen name="new" options={{ title: 'Record', tabBarIcon: icon('add-circle'), tabBarButtonTestID: 'tab-new' }} />
      <Tabs.Screen name="trends" options={{ title: 'Trends', tabBarIcon: icon('stats-chart'), tabBarButtonTestID: 'tab-trends' }} />
      <Tabs.Screen name="profile" options={{ title: 'Profile', tabBarIcon: icon('person-circle'), tabBarButtonTestID: 'tab-profile' }} />
    </Tabs>
  );
}
