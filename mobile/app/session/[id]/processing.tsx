import { Ionicons } from '@expo/vector-icons';
import { router, useLocalSearchParams } from 'expo-router';
import React, { useState } from 'react';
import { Text, View } from 'react-native';
import { api } from '../../../src/api/client';
import type { SessionDetail } from '../../../src/api/types';
import { Button, Card, Screen, ProgressBar } from '../../../src/components/ui';
import { usePolling } from '../../../src/lib/usePolling';
import { colors, font, space } from '../../../src/theme';

export default function Processing() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const [s, setS] = useState<SessionDetail | null>(null);
  const [netErr, setNetErr] = useState(false);

  usePolling(async () => {
    if (!id) return true;
    try {
      const d = await api.session(id);
      setS(d);
      setNetErr(false);
      if (d.status === 'done') {
        router.replace(`/session/${id}`);
        return true;
      }
      if (d.status === 'uploaded' || d.status === 'preview_ready') {
        router.replace(`/session/${id}/hoop`);
        return true;
      }
      return d.status === 'failed';
    } catch {
      setNetErr(true);
      return false;
    }
  }, 3000);

  const failed = s?.status === 'failed';
  const pct = Math.round((s?.progress ?? 0) * 100);

  return (
    <Screen testID="screen-processing" edges={[]}>
      <View style={{ alignItems: 'center', marginTop: space.xxl, marginBottom: space.xl }}>
        <Ionicons name={failed ? 'warning' : 'basketball'} size={56} color={failed ? colors.missed : colors.accent} />
      </View>
      {failed ? (
        <Card testID="processing-failed">
          <Text style={[font.h2, { color: colors.missed }]}>Analysis failed</Text>
          <Text style={[font.body, { color: colors.textMuted, marginTop: space.sm }]}>
            {s?.error || 'Something went wrong while analyzing this video.'}
          </Text>
          <Text style={[font.small, { marginTop: space.md }]}>
            Tip: keep the camera still with the whole shooter and the rim in view, then try again.
          </Text>
        </Card>
      ) : (
        <Card testID="processing-card">
          <Text style={font.h2}>{s?.status === 'queued' ? 'In line for analysis' : 'Analyzing your shots'}</Text>
          <Text style={[font.body, { color: colors.textMuted, marginTop: space.sm, marginBottom: space.lg }]}>
            Analysis runs on our server and takes a few minutes; you can leave this screen. Your session will show up in your feed when it's ready.
          </Text>
          <ProgressBar value={s?.progress ?? 0} testID="processing-bar" />
          <Text style={[font.small, { marginTop: space.sm }]} testID="processing-pct">
            {s ? `${pct}%` : 'Checking status…'}
          </Text>
          {netErr ? <Text style={[font.small, { color: colors.warn, marginTop: space.sm }]}>Connection hiccup, still retrying…</Text> : null}
        </Card>
      )}
      <Button testID="processing-home" title="Back to sessions" variant="secondary" onPress={() => router.replace('/')} style={{ marginTop: space.xl }} />
    </Screen>
  );
}
