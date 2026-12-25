import { Ionicons } from '@expo/vector-icons';
import { Tabs } from 'expo-router';
import React from 'react';
import type { ColorValue } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { TAB_BAR_HEIGHT, colors, text } from '../../src/theme';

type IconName = React.ComponentProps<typeof Ionicons>['name'];
const icon = (on: IconName, off: IconName) =>
  function TabIcon({ color, focused }: { color: ColorValue; focused: boolean }) {
    return <Ionicons name={focused ? on : off} color={color as string} size={24} />;
  };

/**
 * Quiet on purpose: each screen has one volt action, and the tab bar does not compete with it. Three tabs. Recording
 * starts from Today's main button, so the record screen stays a route but has no tab of its own. Tabs never animate.
 */
export default function TabsLayout() {
  const { bottom } = useSafeAreaInsets();
  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: colors.text,
        tabBarInactiveTintColor: colors.textFaint,
        tabBarStyle: { backgroundColor: colors.bg, borderTopWidth: 1, borderTopColor: colors.border, elevation: 0, height: TAB_BAR_HEIGHT + bottom, paddingTop: 6 },
        tabBarLabelStyle: { fontFamily: text.medium, fontSize: 12 },
        animation: 'none',
        sceneStyle: { backgroundColor: colors.bg },
      }}
    >
      <Tabs.Screen name="index" options={{ title: 'Today', tabBarIcon: icon('home', 'home-outline'), tabBarButtonTestID: 'tab-home' }} />
      <Tabs.Screen name="trends" options={{ title: 'Progress', tabBarIcon: icon('bar-chart', 'bar-chart-outline'), tabBarButtonTestID: 'tab-trends' }} />
      <Tabs.Screen name="new" options={{ title: 'Record', href: null }} />
      <Tabs.Screen name="profile" options={{ title: 'You', tabBarIcon: icon('person', 'person-outline'), tabBarButtonTestID: 'tab-profile' }} />
    </Tabs>
  );
}
