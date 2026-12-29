import { router } from 'expo-router';
import React, { useCallback, useState } from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import type { SessionDetail } from '../../src/api/types';
import { useAuth } from '../../src/auth/AuthContext';
import { Actions } from '../../src/components/Actions';
import { GoalRing } from '../../src/components/score/GoalRing';
import { MarkLegend, marksOf, ShotStrip } from '../../src/components/score/ShotMarks';
import { LastRow, ScreenHead } from '../../src/components/score/Today';
import { ErrorBanner, Footer, IconButton, Loading, Screen } from '../../src/components/ui';
import { DEMO, HERE } from '../../src/lib/demo';
import { fmtPct } from '../../src/lib/format';
import { judgedShort } from '../../src/lib/recap';
import { needsCall } from '../../src/lib/shots';
import { useOnFocus } from '../../src/lib/useOnFocus';
import { sample } from '../../src/sample/store';
import { MARGIN, colors, font, maxContentWidth, space } from '../../src/theme';

const SAMPLE_GOAL = 50;

/** The sample's Today. Its shots never count toward the player's streak, goal or records. */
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
  return (
    <SafeAreaView style={styles.safe} edges={['top', 'bottom']} testID="screen-sample-today">
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ alignItems: 'center' }}>
        <View style={styles.column}>
          <ScreenHead over={`Made-up shots, only ${HERE}`} title="Sample session" right={<IconButton testID="sample-exit" icon="close" accessibilityLabel="Leave the sample" onPress={leave} />} />
          <View style={{ marginTop: 14 }}>
            <GoalRing attempts={st.attempts} goal={SAMPLE_GOAL} numberTestID="today-attempts" />
          </View>
          <Text style={[font.body, styles.center]}>A sample never counts toward your streak or your ring.</Text>
          <View style={{ marginTop: space.xl }}>
            <LastRow
              when={`Sample session · ${st.attempts} shots`}
              line={judgedShort(st.made, st.judged)}
              lineTestID="today-judged"
              pct={st.judged ? fmtPct(st.make_pct) : undefined}
            />
          </View>
          <Text style={[font.small, { marginTop: space.md }]} testID="today-detail">
            {pending.length ? `${pending.length} ${DEMO ? (pending.length === 1 ? 'shot has no call yet' : 'shots have no call yet') : pending.length === 1 ? 'shot is too close for the app to call' : 'shots are too close for the app to call'}. You make the call.` : 'Every shot has a call.'}
          </Text>
          <View style={{ marginTop: space.lg, gap: 10 }}>
            <ShotStrip marks={marksOf(s.shots)} />
            <MarkLegend open="No call yet" />
          </View>
        </View>
      </ScrollView>
      <Footer>
        <Actions
          primary={
            pending.length
              ? { testID: 'sample-review', title: `Review ${pending.length} ${pending.length === 1 ? 'shot' : 'shots'}`, onPress: () => router.navigate('/sample/review') }
              : { testID: 'sample-recap', title: 'See the recap', onPress: () => router.navigate('/sample/recap') }
          }
          secondary={DEMO ? undefined : { testID: 'sample-own', title: 'Record your own session', onPress: () => router.push(token ? '/new' : '/film') }}
        />
      </Footer>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  column: { width: '100%', maxWidth: maxContentWidth, paddingHorizontal: MARGIN, paddingBottom: space.xl },
  center: { textAlign: 'center', marginTop: 18 },
});
