import { Ionicons } from '@expo/vector-icons';
import { router } from 'expo-router';
import React, { useCallback, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import type { SessionDetail } from '../../src/api/types';
import { useAuth } from '../../src/auth/AuthContext';
import { ActionDock } from '../../src/components/court/ActionDock';
import { CourtToday } from '../../src/components/court/CourtToday';
import { SkyStatusBar } from '../../src/components/court/SkyStatusBar';
import { ErrorBanner, Loading, Screen } from '../../src/components/ui';
import { fmtPct } from '../../src/lib/format';
import { needsCall } from '../../src/lib/shots';
import { useOnFocus } from '../../src/lib/useOnFocus';
import { sampleMedia } from '../../src/sample/media';
import { sample } from '../../src/sample/store';
import { colors } from '../../src/theme';

const SAMPLE_GOAL = 50;

export default function SampleToday() {
  const { token } = useAuth();
  const [s, setS] = useState<SessionDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  useOnFocus(
    useCallback(async () => {
      try {
        setS(await sample.load());
        setError(null);
      } catch {
        setError('The sample could not be opened. Close the app and try again.');
      }
    }, []),
  );
  const leave = () => (router.canGoBack() ? router.back() : router.replace(token ? '/' : '/welcome'));

  if (!s) return <Screen testID="sample-loading">{error ? <ErrorBanner message={error} /> : <Loading />}</Screen>;
  const st = s.stats!;
  const pending = needsCall(s.shots);
  const next = pending[0];
  return (
    <ScrollView style={{ flex: 1, backgroundColor: colors.bg }} testID="screen-sample-today">
      <SkyStatusBar />
      <CourtToday
        attempts={st.attempts}
        goal={SAMPLE_GOAL}
        left={
          <View>
            <Text style={styles.title} maxFontSizeMultiplier={1.3}>Sample workout</Text>
            <Text style={styles.sub} maxFontSizeMultiplier={1.3}>Made-up shots, only on this phone</Text>
          </View>
        }
        right={
          <Pressable testID="sample-exit" accessibilityRole="button" accessibilityLabel="Leave the sample" onPress={leave} style={styles.exit}>
            <Ionicons name="close" size={26} color={colors.onSky} />
          </Pressable>
        }
        summary={st.judged ? `${fmtPct(st.make_pct)} on ${st.judged} judged` : 'No shots judged yet.'}
        detail={`${st.made} makes, ${st.missed} misses, ${pending.length} pending`}
      >
        <ActionDock
          still={next ? { source: sampleMedia(next.shot_id).thumb!, label: `Shot ${next.shot_id}` } : null}
          primary={
            next
              ? { testID: 'sample-review', title: `Review ${pending.length} ${pending.length === 1 ? 'shot' : 'shots'}`, onPress: () => router.navigate('/sample/review') }
              : { testID: 'sample-recap', title: 'See the recap', onPress: () => router.navigate('/sample/recap') }
          }
          secondary={{ testID: 'sample-own', title: 'Record your own workout', onPress: () => router.push(token ? '/new' : '/signup') }}
        />
      </CourtToday>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  title: { color: colors.onSky, fontSize: 16, fontWeight: '700' },
  sub: { color: colors.onSky, fontSize: 13 },
  exit: { width: 48, height: 48, alignItems: 'flex-end', justifyContent: 'center' },
});
