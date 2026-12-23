import { Ionicons } from '@expo/vector-icons';
import { router, useLocalSearchParams } from 'expo-router';
import React, { useCallback, useState } from 'react';
import { Image, Pressable, StyleSheet, Text, View } from 'react-native';
import type { SessionDetail } from '../../src/api/types';
import { useAuth } from '../../src/auth/AuthContext';
import { RecapHero } from '../../src/components/recap/RecapHero';
import { Button, ErrorBanner, Loading, Screen, SectionTitle } from '../../src/components/ui';
import { confirmAsync } from '../../src/lib/dialogs';
import { needsCall } from '../../src/lib/shots';
import { useOnFocus } from '../../src/lib/useOnFocus';
import { sampleMedia } from '../../src/sample/media';
import { sample } from '../../src/sample/store';
import { colors, display, font, space } from '../../src/theme';

const MARK = {
  made: { icon: 'checkmark', color: colors.made, word: 'made' },
  missed: { icon: 'close', color: colors.missed, word: 'missed' },
  uncertain: { icon: 'help', color: colors.text, word: 'no call' },
  not_a_shot: { icon: 'remove', color: colors.uncertain, word: 'not a shot' },
} as const;

export default function SampleRecap() {
  const { done } = useLocalSearchParams<{ done?: string }>();
  const { token } = useAuth();
  const [s, setS] = useState<SessionDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    try {
      setS(await sample.load());
      setError(null);
    } catch {
      setError('The sample could not be opened. Close the app and try again.');
    }
  }, []);
  useOnFocus(load);

  const reset = async () => {
    if (!(await confirmAsync('Start the sample over?', 'Your calls on the sample are cleared. Your own sessions are not affected.', 'Start over'))) return;
    try {
      await sample.reset();
      router.dismissTo('/sample');
    } catch {
      setError('The sample could not be reset. Try again.');
    }
  };

  if (!s) return <Screen testID="recap-loading">{error ? <ErrorBanner message={error} /> : <Loading />}</Screen>;
  const pending = needsCall(s.shots).length;
  const yours = s.shots.filter((x) => x.correction).length;
  const own = { testID: 'recap-own', title: 'Record your own workout', onPress: () => router.push(token ? '/new' : '/signup') };
  return (
    <Screen testID="screen-recap" edges={['top', 'bottom']}>
      <View style={styles.bar}>
        <Text style={styles.title} accessibilityRole="header">Sample workout</Text>
        <Pressable testID="recap-close" accessibilityRole="button" accessibilityLabel="Back to the sample" onPress={() => router.dismissTo('/sample')} style={styles.close}>
          <Ionicons name="close" size={26} color={colors.text} />
        </Pressable>
      </View>
      <ErrorBanner message={error} />
      <RecapHero
        shots={s.shots}
        celebrate={done === '1' && pending === 0}
        origin={`Simulated session. 20 calls came with it, and you made ${yours}. Nothing here counts toward your own stats or streak.`}
        primary={pending ? { testID: 'recap-review', title: `Review ${pending} ${pending === 1 ? 'shot' : 'shots'}`, onPress: () => router.navigate('/sample/review') } : own}
        secondary={pending ? own : undefined}
      />
      <SectionTitle>Every shot</SectionTitle>
      <View style={styles.sheet} testID="recap-sheet">
        {s.shots.map((x) => {
          const m = MARK[x.final_outcome];
          return (
            <Pressable
              key={x.shot_id}
              testID={`recap-shot-${x.shot_id}`}
              accessibilityRole="button"
              accessibilityLabel={`Shot ${x.shot_id}, ${m.word}. Watch or change it`}
              onPress={() => router.navigate(`/sample/review?shot=${x.shot_id}`)}
              style={styles.cell}
            >
              <Image source={sampleMedia(x.shot_id).thumb!} style={styles.thumb} resizeMode="cover" />
              <Text style={styles.num} allowFontScaling={false}>{x.shot_id}</Text>
              <View style={styles.mark}><Ionicons name={m.icon} size={16} color={m.color} /></View>
            </Pressable>
          );
        })}
      </View>
      <Button testID="recap-reset" title="Start the sample over" variant="ghost" onPress={reset} style={{ marginTop: space.lg }} />
      <Text style={[font.small, { textAlign: 'center' }]}>The player and the court are computer generated.</Text>
    </Screen>
  );
}

const styles = StyleSheet.create({
  bar: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: space.sm },
  title: { color: colors.text, fontSize: 16, fontWeight: '700' },
  close: { width: 48, height: 48, alignItems: 'flex-end', justifyContent: 'center' },
  sheet: { flexDirection: 'row', flexWrap: 'wrap', marginHorizontal: -2 },
  cell: { width: '25%', aspectRatio: 0.74, padding: 2 },
  thumb: { width: '100%', height: '100%', backgroundColor: colors.surface },
  num: { position: 'absolute', left: 8, bottom: 4, fontFamily: display.bold, fontSize: 20, lineHeight: 24, color: colors.text, textShadowColor: '#000', textShadowRadius: 5 },
  mark: { position: 'absolute', right: 6, bottom: 6, width: 24, height: 24, backgroundColor: colors.bg, alignItems: 'center', justifyContent: 'center' },
});
