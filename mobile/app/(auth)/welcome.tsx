import { router } from 'expo-router';
import React, { useCallback, useState } from 'react';
import { Image, Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import Svg, { Defs, LinearGradient, Rect, Stop } from 'react-native-svg';
import { useServer } from '../../src/components/capture/useServer';
import { ActionDock } from '../../src/components/court/ActionDock';
import { needsCall } from '../../src/lib/shots';
import { useOnFocus } from '../../src/lib/useOnFocus';
import { sample } from '../../src/sample/store';
import { colors, display, font } from '../../src/theme';

const FILM = require('../../assets/sample/film-frame.jpg');

export default function Welcome() {
  const win = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const { origin } = useServer();
  const online = origin !== null;
  const [started, setStarted] = useState(false);
  const [left, setLeft] = useState(0);
  useOnFocus(
    useCallback(async () => {
      const s = await sample.load().catch(() => null);
      setStarted(!!s?.shots.some((x) => x.correction));
      setLeft(s ? needsCall(s.shots).length : 0);
    }, []),
  );

  const width = Math.min(win.width, 520);
  const wide = win.width > win.height && win.height < 560;
  const height = wide ? Math.max(win.height, 390) : Math.max(win.height, 620);
  const size = wide ? 92 : width * 0.32;
  const trySample = { testID: 'welcome-sample', title: started ? (left ? `Sample workout, ${left} left` : 'Open the sample workout') : 'Try a sample workout', onPress: () => router.push('/sample') };
  const signup = { testID: 'welcome-signup', title: online ? 'Create account' : 'Record your own workout', onPress: () => router.push(online ? '/signup' : '/film') };

  return (
    <ScrollView style={{ flex: 1, backgroundColor: colors.bg }} contentContainerStyle={{ alignItems: 'center' }} testID="screen-welcome">
      <View style={{ width, minHeight: height, justifyContent: 'flex-end' }}>
        <Image source={FILM} style={{ position: 'absolute', top: insets.top + size * 0.62, width, height: (width * 16) / 9 }} accessible={false} />
        <Svg width="100%" height="100%" style={StyleSheet.absoluteFill} pointerEvents="none">
          <Defs>
            <LinearGradient id="g" x1="0" y1="0" x2="0" y2="1">
              <Stop offset="0" stopColor={colors.bg} stopOpacity="1" />
              <Stop offset="0.2" stopColor={colors.bg} stopOpacity="0" />
              <Stop offset="0.55" stopColor={colors.bg} stopOpacity="0" />
              <Stop offset="0.72" stopColor={colors.bg} stopOpacity="0.88" />
              <Stop offset="1" stopColor={colors.bg} stopOpacity="1" />
            </LinearGradient>
          </Defs>
          <Rect width="100%" height="100%" fill="url(#g)" />
        </Svg>
        <Text accessibilityRole="header" accessibilityLabel="All Net AI" allowFontScaling={false} style={[styles.brand, { top: insets.top + 8 - size * 0.12, left: -size * 0.03, fontSize: size, lineHeight: size * 1.2 }]}>All Net</Text>
        <View style={{ paddingHorizontal: 20, paddingBottom: insets.bottom + 8 }}>
          <Text style={[styles.line, wide && { fontSize: 28, lineHeight: 30 }]} maxFontSizeMultiplier={1.4}>Film your shots. See every one again.</Text>
          <Text style={[font.body, { color: '#C9CCCB', marginTop: 6, marginBottom: 18, lineHeight: 21 }]} maxFontSizeMultiplier={1.5}>
            {online ? 'You make the call on the close ones. Free while in beta.' : 'Try it now with a simulated workout. No account or internet needed.'}
          </Text>
          <ActionDock primary={online ? signup : trySample} secondary={online ? trySample : signup} />
          <View style={styles.links}>
            {online ? (
              <Pressable testID="welcome-login" accessibilityRole="button" onPress={() => router.push('/login')} style={styles.link}>
                <Text style={styles.linkText}>Log in</Text>
              </Pressable>
            ) : (
              <Pressable testID="welcome-server" accessibilityRole="button" onPress={() => router.push('/server')} style={styles.link}>
                <Text style={styles.linkText}>Connect to a server</Text>
              </Pressable>
            )}
            <Pressable testID="welcome-privacy" accessibilityRole="link" onPress={() => router.push('/privacy')} style={styles.link}>
              <Text style={styles.linkText}>Privacy and beta terms</Text>
            </Pressable>
          </View>
        </View>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  brand: { position: 'absolute', fontFamily: display.heavy, color: colors.text, textTransform: 'uppercase', includeFontPadding: false, letterSpacing: -1 },
  line: { fontFamily: display.heavy, fontSize: 38, lineHeight: 39, color: colors.text, textTransform: 'uppercase' },
  links: { flexDirection: 'row', flexWrap: 'wrap', columnGap: 16, justifyContent: 'space-between', marginTop: 6 },
  link: { minHeight: 48, justifyContent: 'center' },
  linkText: { color: colors.text, fontSize: 15, fontWeight: '600' },
});
