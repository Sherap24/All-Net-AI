import { router } from 'expo-router';
import React, { useCallback, useState } from 'react';
import { Animated, Image, Linking, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import type { SessionDetail } from '../../src/api/types';
import { Actions } from '../../src/components/Actions';
import { useServer } from '../../src/components/capture/useServer';
import { useEnter } from '../../src/components/score/motion';
import { marksOf, ShotStrip } from '../../src/components/score/ShotMarks';
import { Footer } from '../../src/components/ui';
import { CODE_URL, DEMO } from '../../src/lib/demo';
import { needsCall } from '../../src/lib/shots';
import { useOnFocus } from '../../src/lib/useOnFocus';
import { sample } from '../../src/sample/store';
import { MARGIN, colors, display, font, maxContentWidth, space, text } from '../../src/theme';

const ICON = require('../../assets/icon.png');

export default function Welcome() {
  const { origin } = useServer();
  const online = origin !== null;
  const [s, setS] = useState<SessionDetail | null>(null);
  useOnFocus(
    useCallback(async () => {
      setS(await sample.load().catch(() => null));
    }, []),
  );
  const started = !!s?.shots.some((x) => x.correction);
  const left = s ? needsCall(s.shots).length : 0;
  const st = s?.stats;
  const enter = useEnter(0, { run: !!s });

  const trySample = { testID: 'welcome-sample', title: started ? (left ? `Sample session, ${left} left` : 'Open the sample session') : 'Try a sample session', onPress: () => router.navigate('/sample') };
  const code = { testID: 'welcome-code', title: 'See the code on GitHub', onPress: () => void Linking.openURL(CODE_URL) };
  const signup = { testID: 'welcome-signup', title: online ? 'Record a session' : 'Record your own session', onPress: () => router.navigate(online ? '/signup' : '/film') };

  return (
    <SafeAreaView style={styles.safe} edges={['top', 'bottom']} testID="screen-welcome">
      <ScrollView style={{ flex: 1 }} contentContainerStyle={styles.scroll}>
        <View style={styles.column}>
          <View style={styles.brand}>
            <Image source={ICON} style={styles.icon} accessible={false} />
            <Text style={styles.word} accessibilityRole="header" maxFontSizeMultiplier={1.2}>Airball</Text>
          </View>
          <View style={{ flex: 1, minHeight: space.xxl }} />
          {s && st ? (
            <Animated.View style={[{ gap: 10 }, enter]}>
              <ShotStrip marks={marksOf(s.shots)} size={14} gap={12} />
              <Text style={font.small}>
                Every shot, in order. This sample: {st.attempts} shots, {st.made} of {st.judged} judged went in.
              </Text>
            </Animated.View>
          ) : null}
          <Text style={[font.d2, { marginTop: space.xxl }]} maxFontSizeMultiplier={1.3}>
            Film your shots.{'\n'}See every one.
          </Text>
          <Text style={[font.body, { color: colors.textMuted, marginTop: space.md }]} maxFontSizeMultiplier={1.4}>
            {DEMO
              ? 'Go through a made-up session here, shot by shot. In the real app, finding and calling shots works on Android only.'
              : online
              ? 'Prop your phone up and shoot. Airball counts every attempt, and you call the close ones, so your numbers stay honest.'
              : 'Prop your phone up and shoot, or try a made-up session first. No account or internet needed.'}
          </Text>
          <View style={{ flex: 1, minHeight: space.xl }} />
        </View>
      </ScrollView>
      <Footer>
        <Actions primary={online ? signup : trySample} secondary={DEMO ? code : online ? trySample : signup} />
        <View style={styles.links}>
          {online ? (
            <Pressable testID="welcome-login" accessibilityRole="button" accessibilityLabel="I have an account. Log in" onPress={() => router.navigate('/login')} style={styles.link}>
              <Text style={styles.linkText}>
                I have an account. <Text style={styles.linkStrong}>Log in</Text>
              </Text>
            </Pressable>
          ) : null}
          <Pressable testID="welcome-privacy" accessibilityRole="link" onPress={() => router.navigate('/privacy')} style={styles.link}>
            <Text style={styles.linkText}>Privacy</Text>
          </Pressable>
        </View>
      </Footer>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  scroll: { flexGrow: 1, alignItems: 'center' },
  column: { flex: 1, width: '100%', maxWidth: maxContentWidth, paddingHorizontal: MARGIN },
  brand: { flexDirection: 'row', alignItems: 'center', gap: 10, minHeight: 56, marginTop: 8 },
  icon: { width: 36, height: 36, borderRadius: 9 },
  word: { fontFamily: display.num, fontSize: 26, lineHeight: 30, color: colors.text },
  links: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', columnGap: 16 },
  link: { minHeight: 48, justifyContent: 'center' },
  linkText: { fontFamily: text.medium, fontSize: 15, color: colors.textMuted },
  linkStrong: { fontFamily: text.semibold, fontSize: 15, color: colors.text, textDecorationLine: 'underline' },
});
