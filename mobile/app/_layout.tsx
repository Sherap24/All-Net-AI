import { Barlow_400Regular } from '@expo-google-fonts/barlow/400Regular';
import { Barlow_500Medium } from '@expo-google-fonts/barlow/500Medium';
import { Barlow_600SemiBold } from '@expo-google-fonts/barlow/600SemiBold';
import { BarlowCondensed_600SemiBold } from '@expo-google-fonts/barlow-condensed/600SemiBold';
import { useFonts } from 'expo-font';
import { DarkTheme, Stack, ThemeProvider } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import React from 'react';
import { ActivityIndicator, View } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { ACCOUNTS } from '../src/api/config';
import { AuthProvider, useAuth } from '../src/auth/AuthContext';
import { DemoBar } from '../src/components/DemoBar';
import { DEMO } from '../src/lib/demo';
import { colors, text } from '../src/theme';

const theme = {
  ...DarkTheme,
  colors: {
    ...DarkTheme.colors,
    primary: colors.accent,
    background: colors.bg,
    card: colors.surface,
    text: colors.text,
    border: colors.border,
  },
  fonts: {
    regular: { fontFamily: text.regular, fontWeight: '400' as const },
    medium: { fontFamily: text.medium, fontWeight: '500' as const },
    bold: { fontFamily: text.semibold, fontWeight: '600' as const },
    heavy: { fontFamily: text.semibold, fontWeight: '600' as const },
  },
};

const stackScreenOptions = {
  headerStyle: { backgroundColor: colors.bg },
  headerTintColor: colors.text,
  headerTitleStyle: { fontFamily: text.semibold, fontSize: 17 },
  headerShadowVisible: false,
  contentStyle: { backgroundColor: colors.bg },
} as const;

function RootNavigator() {
  const { ready, token } = useAuth();
  // If a font fails to load, fall back to the system font rather than block the app.
  const [fontsLoaded, fontError] = useFonts({ Barlow_400Regular, Barlow_500Medium, Barlow_600SemiBold, BarlowCondensed_600SemiBold });
  if (!ready || (!fontsLoaded && !fontError)) {
    return (
      <View style={{ flex: 1, backgroundColor: colors.bg, alignItems: 'center', justifyContent: 'center' }} testID="boot">
        <ActivityIndicator color={colors.textMuted} />
      </View>
    );
  }
  const authed = !!token;
  return (
    <Stack screenOptions={stackScreenOptions}>
      <Stack.Protected guard={authed}>
        <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
        <Stack.Screen name="session/[id]/index" options={{ title: 'Session' }} />
        <Stack.Screen name="session/[id]/hoop" options={{ title: 'Confirm the hoop' }} />
        <Stack.Screen name="session/[id]/processing" options={{ title: 'Analyzing', headerBackVisible: true }} />
        <Stack.Screen name="session/[id]/review" options={{ headerShown: false }} />
      </Stack.Protected>
      {/* Signing up from inside the sample must land in the app, not back on the sample. */}
      <Stack.Protected guard={!authed} redirectTo="(tabs)">
        <Stack.Screen name="(auth)" options={{ headerShown: false }} />
      </Stack.Protected>
      <Stack.Screen name="sample" options={{ headerShown: false }} />
      <Stack.Protected guard={!DEMO}>
        <Stack.Screen name="film" options={{ headerShown: false }} />
      </Stack.Protected>
      <Stack.Protected guard={ACCOUNTS}>
        <Stack.Screen name="server" options={{ title: 'Server' }} />
      </Stack.Protected>
      <Stack.Screen name="privacy" options={{ title: 'Privacy & beta terms', presentation: 'modal' }} />
    </Stack>
  );
}

export default function RootLayout() {
  return (
    <SafeAreaProvider>
      <ThemeProvider value={theme}>
        <AuthProvider>
          <StatusBar style="light" />
          {DEMO ? <DemoBar /> : null}
          <RootNavigator />
        </AuthProvider>
      </ThemeProvider>
    </SafeAreaProvider>
  );
}
