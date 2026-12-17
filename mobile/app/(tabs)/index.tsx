import { Ionicons } from '@expo/vector-icons';
import { router } from 'expo-router';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { RefreshControl, Text, View } from 'react-native';
import { api } from '../../src/api/client';
import type { MeSummary, SessionSummary } from '../../src/api/types';
import { SessionCard } from '../../src/components/SessionCard';
import { SetupTips } from '../../src/components/SetupTips';
import { Button, Card, ErrorBanner, Loading, Screen, SectionTitle, Stat } from '../../src/components/ui';
import { useAuth } from '../../src/auth/AuthContext';
import { fmtPct } from '../../src/lib/format';
import { useOnFocus } from '../../src/lib/useOnFocus';
import { colors, font, space } from '../../src/theme';

function openSession(s: SessionSummary) {
  if (s.status === 'uploaded' || s.status === 'preview_ready') router.push(`/session/${s.id}/hoop`);
  else if (s.status === 'queued' || s.status === 'processing') router.push(`/session/${s.id}/processing`);
  else router.push(`/session/${s.id}`);
}

export default function Home() {
  const { user } = useAuth();
  const [sessions, setSessions] = useState<SessionSummary[] | null>(null);
  const [summary, setSummary] = useState<MeSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const load = useCallback(async () => {
    try {
      const [s, m] = await Promise.all([api.sessions(), api.summary().catch(() => null)]);
      setSessions(s.sessions);
      setSummary(m);
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useOnFocus(load);

  // While something is processing, refresh the feed every 5 s.
  useEffect(() => {
    const busy = sessions?.some((s) => ['uploaded', 'queued', 'processing'].includes(s.status));
    if (timer.current) clearTimeout(timer.current);
    if (busy) timer.current = setTimeout(() => void load(), 5000);
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [sessions, load]);

  const onRefresh = async () => {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  };

  const first = user?.display_name?.split(' ')[0];

  return (
    <Screen
      testID="screen-home"
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={colors.accent} />}
    >
      <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: space.lg }}>
        <View>
          <Text style={font.small}>{first ? `Hey ${first}` : 'Welcome'}</Text>
          <Text style={font.h1}>Your sessions</Text>
        </View>
        <Button testID="home-new-session" title="New" icon="add" small onPress={() => router.push('/new')} />
      </View>

      {summary && summary.sessions > 0 ? (
        <Card testID="home-summary" style={{ marginBottom: space.lg }}>
          <View style={{ flexDirection: 'row' }}>
            <Stat label="Sessions" value={String(summary.sessions)} />
            <Stat label="Attempts" value={String(summary.attempts)} />
            <Stat label="Make %" value={fmtPct(summary.make_pct)} color={colors.accent} />
            <Stat label="Day streak" value={`${summary.streak_days}`} />
          </View>
        </Card>
      ) : null}

      <ErrorBanner message={error} />

      {sessions === null && !error ? <Loading /> : null}

      {sessions && sessions.length === 0 ? (
        <View testID="home-empty">
          <Card style={{ alignItems: 'center', paddingVertical: space.xxl, marginBottom: space.lg }}>
            <Ionicons name="basketball-outline" size={48} color={colors.accent} />
            <Text style={[font.h2, { marginTop: space.md }]}>No sessions yet</Text>
            <Text style={[font.small, { textAlign: 'center', marginTop: space.xs, marginBottom: space.lg }]}>
              Record a shooting session and we'll track every shot.
            </Text>
            <Button testID="home-record-first" title="Record your first session" icon="videocam" onPress={() => router.push('/new')} />
          </Card>
          <SetupTips />
        </View>
      ) : null}

      {sessions && sessions.length > 0 ? (
        <>
          <SectionTitle right={<Button testID="home-refresh" title="Refresh" variant="ghost" small icon="refresh" onPress={onRefresh} />}>Activity</SectionTitle>
          {sessions.map((s, i) => (
            <SessionCard key={s.id} s={s} index={i} onPress={() => openSession(s)} />
          ))}
        </>
      ) : null}
    </Screen>
  );
}
