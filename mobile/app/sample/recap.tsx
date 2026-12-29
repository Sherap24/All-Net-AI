import { router, useLocalSearchParams } from 'expo-router';
import React, { useCallback, useState } from 'react';
import { Image, Linking, Pressable, StyleSheet, Text, View } from 'react-native';
import type { SessionDetail } from '../../src/api/types';
import { useAuth } from '../../src/auth/AuthContext';
import { RecapHero } from '../../src/components/recap/RecapHero';
import { ShotMark } from '../../src/components/score/ShotMarks';
import { Button, ErrorBanner, IconButton, Loading, Screen, SectionTitle } from '../../src/components/ui';
import { CODE_URL, DEMO, HERE } from '../../src/lib/demo';
import { confirmAsync } from '../../src/lib/dialogs';
import { needsCall } from '../../src/lib/shots';
import { useOnFocus } from '../../src/lib/useOnFocus';
import { sampleMedia } from '../../src/sample/media';
import { sample } from '../../src/sample/store';
import { colors, display, font, space } from '../../src/theme';

const MARK = {
  made: { mark: 'made', word: 'made' },
  missed: { mark: 'missed', word: 'missed' },
  uncertain: { mark: 'open', word: 'no call' },
  not_a_shot: { mark: null, word: 'not a shot' },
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
  const own = DEMO
    ? { testID: 'recap-code', title: 'See the code on GitHub', onPress: () => void Linking.openURL(CODE_URL) }
    : { testID: 'recap-own', title: 'Record your own session', onPress: () => router.push(token ? '/new' : '/film') };
  return (
    <Screen testID="screen-recap" edges={['top', 'bottom']}>
      <View style={styles.bar}>
        <View style={{ flex: 1 }}>
          <Text style={font.h3} accessibilityRole="header">Sample session</Text>
          <Text style={font.small}>{s.shots.length} shots · made-up, only {HERE}</Text>
        </View>
        <IconButton testID="recap-close" icon="close" accessibilityLabel="Back to the sample" onPress={() => router.dismissTo('/sample')} />
      </View>
      <ErrorBanner message={error} />
      <RecapHero
        shots={s.shots}
        celebrate={done === '1' && pending === 0}
        origin={`Simulated session. 20 calls came with it, and you made ${yours}.`}
        rows={[{ icon: 'information-circle-outline', title: 'A sample never counts', sub: 'Your streak, ring and records only count your own sessions.' }]}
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
              {m.mark ? <View style={styles.mark}><ShotMark mark={m.mark} size={12} /></View> : null}
            </Pressable>
          );
        })}
      </View>
      <Button testID="recap-reset" title="Start the sample over" variant="secondary" onPress={reset} style={{ marginTop: space.lg }} />
      <Text style={[font.small, { textAlign: 'center' }]}>The player and the court are computer generated.</Text>
    </Screen>
  );
}

const styles = StyleSheet.create({
  bar: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: space.sm },
  sheet: { flexDirection: 'row', flexWrap: 'wrap', marginHorizontal: -2 },
  cell: { width: '25%', aspectRatio: 0.74, padding: 2 },
  thumb: { width: '100%', height: '100%', backgroundColor: colors.surface, borderRadius: 10 },
  num: { position: 'absolute', left: 8, bottom: 4, fontFamily: display.num, fontSize: 18, lineHeight: 22, color: colors.text, textShadowColor: '#000', textShadowRadius: 5 },
  mark: { position: 'absolute', right: 6, bottom: 6, width: 24, height: 24, borderRadius: 12, backgroundColor: colors.bg, alignItems: 'center', justifyContent: 'center' },
});
