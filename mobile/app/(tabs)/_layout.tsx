import { Ionicons } from '@expo/vector-icons';
import { Tabs } from 'expo-router';
import React from 'react';
import { Pressable, View, type ColorValue } from 'react-native';
import { colors } from '../../src/theme';

type IconName = React.ComponentProps<typeof Ionicons>['name'];
const icon = (name: IconName) =>
  function TabIcon({ color, size }: { color: ColorValue; size: number }) {
    return <Ionicons name={name} color={color as string} size={size} />;
  };

/** The record tab is a raised volt button in the middle of the bar. */
function RecordButton(props: React.ComponentProps<typeof Pressable> & { testID?: string }) {
  const { onPress, testID } = props;
  return (
    <Pressable
      onPress={onPress}
      testID={testID}
      accessibilityRole="button"
      accessibilityLabel="Record a session"
      style={{ flex: 1, alignItems: 'center' }}
    >
      <View
        style={{
          width: 58,
          height: 58,
          marginTop: -22,
          borderRadius: 29,
          backgroundColor: colors.accent,
          alignItems: 'center',
          justifyContent: 'center',
          borderWidth: 5,
          borderColor: colors.bg,
        }}
      >
        <Ionicons name="videocam" size={26} color={colors.onAccent} />
      </View>
    </Pressable>
  );
}

export default function TabsLayout() {
  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: colors.accent,
        tabBarInactiveTintColor: colors.textMuted,
        tabBarStyle: { backgroundColor: '#111418', borderTopColor: colors.border, minHeight: 64, paddingTop: 6 },
        tabBarLabelStyle: { fontSize: 11, fontWeight: '600' },
        sceneStyle: { backgroundColor: colors.bg },
      }}
    >
      <Tabs.Screen name="index" options={{ title: 'Today', tabBarIcon: icon('home'), tabBarButtonTestID: 'tab-home' }} />
      <Tabs.Screen name="trends" options={{ title: 'Progress', tabBarIcon: icon('stats-chart'), tabBarButtonTestID: 'tab-trends' }} />
      <Tabs.Screen
        name="new"
        options={{
          title: 'Record',
          tabBarButtonTestID: 'tab-new',
          tabBarButton: (p) => <RecordButton onPress={p.onPress} testID="tab-new" />,
        }}
      />
      <Tabs.Screen name="profile" options={{ title: 'You', tabBarIcon: icon('person'), tabBarButtonTestID: 'tab-profile' }} />
    </Tabs>
  );
}
