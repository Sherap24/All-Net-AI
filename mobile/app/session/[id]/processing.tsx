import { router, useLocalSearchParams } from 'expo-router';
import React, { useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { ApiError, api } from '../../../src/api/client';
import type { SessionDetail } from '../../../src/api/types';
import { Offline } from '../../../src/components/capture/Offline';
import { Button, ProgressBar, Screen } from '../../../src/components/ui';
import { usePolling } from '../../../src/lib/usePolling';
import { colors, display, font, space } from '../../../src/theme';

export default function Processing() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const [s, setS] = useState<SessionDetail | null>(null);
  const [gone, setGone] = useState(false);
  const [offlineMs, setOfflineMs] = useState<number | null>(null);

  const pollNow = usePolling(
    async (isActive) => {
      if (!id) return true;
      let d;
      try {
        d = await api.session(id);
      } catch (e) {
        if (!(e instanceof ApiError && e.status === 404)) throw e;
        setGone(true);
        return true;
      }
      // Left while the answer was on its way: don't pull the player back here.
      if (!isActive()) return false;
      setS(d);
      setOfflineMs(null);
      if (d.status === 'done') {
        router.replace(`/session/${id}`);
        return true;
      }
      if (d.status === 'uploaded' || d.status === 'preview_ready') {
        router.replace(`/session/${id}/hoop`);
        return true;
      }
      return d.status === 'failed';
    },
    3000,
    (_e, ms) => setOfflineMs(ms),
  );

  const home = (
    <Button testID="processing-home" title="Back to sessions" variant="secondary" onPress={() => router.dismissTo('/')} style={{ marginTop: space.md }} />
  );

  if (gone || s?.status === 'failed') {
    return (
      <Screen testID="screen-processing" edges={[]}>
        <View testID="processing-failed" style={{ marginBottom: space.xl }}>
          <Text style={font.h1}>{gone ? 'This session is gone' : "We couldn't analyze this one"}</Text>
          <Text style={[font.body, styles.body]}>
            {gone ? 'It is no longer on the server.' : s?.error || 'Something went wrong on the server. No shots were counted.'}
          </Text>
          {!gone ? (
            <Text style={[font.body, styles.body]}>It helps to keep the phone still, with you and the rim in the picture the whole time.</Text>
          ) : null}
        </View>
        <Button testID="processing-again" title="Film another" onPress={() => router.dismissTo('/new')} />
        {home}
      </Screen>
    );
  }

  const queued = !s || s.status === 'queued';
  const pct = Math.round((s?.progress ?? 0) * 100);
  return (
    <Screen testID="screen-processing" edges={[]}>
      <View testID="processing-card" style={{ marginBottom: space.xl }}>
        <Text style={font.h1}>{!s ? 'Checking on it' : queued ? 'In line' : 'Watching your shots'}</Text>
        {s ? (
          <>
            <Text style={styles.pct} testID="processing-pct" accessibilityLabel={`${pct} percent done`}>{pct}%</Text>
            <ProgressBar value={s.progress ?? 0} testID="processing-bar" />
          </>
        ) : null}
        {offlineMs !== null ? (
          <Offline retryMs={offlineMs} onRetry={pollNow} note="The analysis runs there, not on your phone, so nothing is lost." />
        ) : (
          <Text style={[font.body, styles.body, { marginTop: space.lg }]}>
            {queued ? 'Your video starts when the ones before it are done. ' : 'This takes a few minutes. '}
            You can leave this screen or close the app. The session will be in your list.
          </Text>
        )}
      </View>
      {home}
    </Screen>
  );
}

const styles = StyleSheet.create({
  body: { color: colors.textMuted, lineHeight: 22, marginTop: space.sm },
  pct: { fontFamily: display.num, fontSize: 96, lineHeight: 96, color: colors.text, marginTop: space.lg, fontVariant: ['tabular-nums'] },
});
