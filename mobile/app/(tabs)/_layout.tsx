import { Ionicons } from '@expo/vector-icons';
import { Tabs } from 'expo-router';
import React from 'react';
import type { ColorValue } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { TAB_BAR_HEIGHT, colors } from '../../src/theme';

type IconName = React.ComponentProps<typeof Ionicons>['name'];
const icon = (on: IconName, off: IconName) =>
  function TabIcon({ color, focused }: { color: ColorValue; focused: boolean }) {
    return <Ionicons name={focused ? on : off} color={color as string} size={24} />;
  };

/** Quiet on purpose: each screen has one yellow action, and the tab bar does not compete with it. */
export default function TabsLayout() {
  const { bottom } = useSafeAreaInsets();
  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: colors.text,
        tabBarInactiveTintColor: colors.textMuted,
        tabBarStyle: { backgroundColor: colors.bg, borderTopWidth: 0, elevation: 0, height: TAB_BAR_HEIGHT + bottom, paddingTop: 4 },
        tabBarLabelStyle: { fontSize: 12, fontWeight: '600' },
        sceneStyle: { backgroundColor: colors.bg },
      }}
    >
      <Tabs.Screen name="index" options={{ title: 'Today', tabBarIcon: icon('basketball', 'basketball-outline'), tabBarButtonTestID: 'tab-home' }} />
      <Tabs.Screen name="trends" options={{ title: 'Progress', tabBarIcon: icon('stats-chart', 'stats-chart-outline'), tabBarButtonTestID: 'tab-trends' }} />
      <Tabs.Screen name="new" options={{ title: 'Record', tabBarIcon: icon('radio-button-on', 'radio-button-on-outline'), tabBarButtonTestID: 'tab-new' }} />
      <Tabs.Screen name="profile" options={{ title: 'You', tabBarIcon: icon('person', 'person-outline'), tabBarButtonTestID: 'tab-profile' }} />
    </Tabs>
  );
}
