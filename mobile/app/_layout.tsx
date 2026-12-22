import { BigShoulders_800ExtraBold } from '@expo-google-fonts/big-shoulders/800ExtraBold';
import { BigShoulders_900Black } from '@expo-google-fonts/big-shoulders/900Black';
import { BigShouldersStencil_900Black } from '@expo-google-fonts/big-shoulders-stencil/900Black';
import { SedgwickAveDisplay_400Regular } from '@expo-google-fonts/sedgwick-ave-display/400Regular';
import { useFonts } from 'expo-font';
import { DarkTheme, Stack, ThemeProvider } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import React from 'react';
import { ActivityIndicator, View } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { AuthProvider, useAuth } from '../src/auth/AuthContext';
import { colors } from '../src/theme';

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
};

const stackScreenOptions = {
  headerStyle: { backgroundColor: colors.bg },
  headerTintColor: colors.text,
  headerShadowVisible: false,
  contentStyle: { backgroundColor: colors.bg },
} as const;

function RootNavigator() {
  const { ready, token } = useAuth();
  // If the display font fails to load, fall back to the system font rather than block the app.
  const [fontsLoaded, fontError] = useFonts({ BigShoulders_800ExtraBold, BigShoulders_900Black, BigShouldersStencil_900Black, SedgwickAveDisplay_400Regular });
  if (!ready || (!fontsLoaded && !fontError)) {
    return (
      <View style={{ flex: 1, backgroundColor: colors.bg, alignItems: 'center', justifyContent: 'center' }} testID="boot">
        <ActivityIndicator color={colors.accent} />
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
      <Stack.Screen name="film" options={{ headerShown: false }} />
      <Stack.Screen name="server" options={{ title: 'Server' }} />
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
          <RootNavigator />
        </AuthProvider>
      </ThemeProvider>
    </SafeAreaProvider>
  );
}
