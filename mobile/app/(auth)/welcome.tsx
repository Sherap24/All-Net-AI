import { router } from 'expo-router';
import React, { useCallback, useState } from 'react';
import { Image, Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useServer } from '../../src/components/capture/useServer';
import { ActionDock } from '../../src/components/court/ActionDock';
import { SkyStatusBar } from '../../src/components/court/SkyStatusBar';
import { needsCall } from '../../src/lib/shots';
import { useOnFocus } from '../../src/lib/useOnFocus';
import { sample } from '../../src/sample/store';
import { colors, display, font } from '../../src/theme';

const CITY = require('../../assets/court/city.jpg');
const HOOP = require('../../assets/court/hoop.png');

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
  const [words, setWords] = useState(330);
  // The sky is what the words leave free. The name comes first, then the hoop takes the rest.
  const sky = height - words;
  const tight = !wide && win.height < 720;
  const size = Math.min(width * 0.325, Math.max(72, (sky - insets.top) * 0.36));
  const nameEnd = insets.top + size * 0.98;
  const hoopTop = wide ? insets.top + 4 : nameEnd;
  const hoopH = Math.max(90, Math.min(width * 0.93, sky - hoopTop - 18));
  // Sideways there is little sky, so the skyline repeats at a smaller size.
  const tiles = wide ? 3 : 1;
  const cityW = width / tiles;
  const trySample = { testID: 'welcome-sample', title: started ? (left ? `Sample workout, ${left} left` : 'Open the sample workout') : 'Try a sample workout', onPress: () => router.navigate('/sample') };
  const signup = { testID: 'welcome-signup', title: online ? 'Create account' : 'Record your own workout', onPress: () => router.navigate(online ? '/signup' : '/film') };

  return (
    <ScrollView style={{ flex: 1, backgroundColor: colors.bg }} contentContainerStyle={{ alignItems: 'center' }} testID="screen-welcome">
      <SkyStatusBar />
      <View style={{ width, minHeight: height, justifyContent: 'flex-end', overflow: 'hidden', backgroundColor: colors.sky }}>
        <View style={{ position: 'absolute', left: 0, right: 0, bottom: 0, height: words, backgroundColor: colors.bg }} />
        {Array.from({ length: tiles }, (_, i) => (
          <Image key={i} source={CITY} style={{ position: 'absolute', left: i * cityW, bottom: words - (cityW * 80) / 1080, width: cityW + 1, height: (cityW * 520) / 1080 }} accessible={false} />
        ))}
        <Image source={HOOP} style={{ position: 'absolute', right: 0, top: hoopTop, width: (hoopH * 880) / 960, height: hoopH }} accessible={false} />
        <Text accessibilityRole="header" accessibilityLabel="Airball" allowFontScaling={false} style={[styles.brand, { top: insets.top + 6 - size * 0.12, fontSize: size, lineHeight: size * 1.5 }]}>Airball</Text>
        <View style={{ paddingHorizontal: 20, paddingBottom: insets.bottom + 8 }} onLayout={(e) => setWords(e.nativeEvent.layout.height)}>
          <Text style={[styles.line, (wide || tight) && { fontSize: 30, lineHeight: 32 }]} maxFontSizeMultiplier={1.4}>Film your shots. See every one again.</Text>
          <Text style={[font.body, { color: colors.textMuted, marginTop: 6, marginBottom: 18, lineHeight: 21 }]} maxFontSizeMultiplier={1.5}>
            {online ? 'You make the call on the close ones. Free while in beta.' : 'Try it now with a simulated workout. No account or internet needed.'}
          </Text>
          <ActionDock primary={online ? signup : trySample} secondary={online ? trySample : signup} />
          <View style={styles.links}>
            {online ? (
              <Pressable testID="welcome-login" accessibilityRole="button" onPress={() => router.navigate('/login')} style={styles.link}>
                <Text style={styles.linkText}>Log in</Text>
              </Pressable>
            ) : (
              <Pressable testID="welcome-server" accessibilityRole="button" onPress={() => router.navigate('/server')} style={styles.link}>
                <Text style={styles.linkText}>Connect to a server</Text>
              </Pressable>
            )}
            <Pressable testID="welcome-privacy" accessibilityRole="link" onPress={() => router.navigate('/privacy')} style={styles.link}>
              <Text style={styles.linkText}>Privacy and beta terms</Text>
            </Pressable>
          </View>
        </View>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  brand: { position: 'absolute', left: 16, fontFamily: display.tag, color: colors.onSky, includeFontPadding: false },
  line: { fontFamily: display.heavy, fontSize: 38, lineHeight: 39, color: colors.text, textTransform: 'uppercase' },
  links: { flexDirection: 'row', flexWrap: 'wrap', columnGap: 16, justifyContent: 'space-between', marginTop: 6 },
  link: { minHeight: 48, justifyContent: 'center' },
  linkText: { color: colors.text, fontSize: 15, fontWeight: '600' },
});
