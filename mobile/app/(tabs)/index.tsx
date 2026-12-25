import { Ionicons } from '@expo/vector-icons';
import { router } from 'expo-router';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api } from '../../src/api/client';
import type { MeSummary, SessionSummary } from '../../src/api/types';
import { useAuth } from '../../src/auth/AuthContext';
import { Actions, type DockAction } from '../../src/components/Actions';
import { useCaptureRecovery } from '../../src/components/capture/useCaptureRecovery';
import { WeekStrip } from '../../src/components/score/Days';
import { GoalRing } from '../../src/components/score/GoalRing';
import { Avatar, LastRow, ScreenHead, StatCell } from '../../src/components/score/Today';
import { SessionCard, whenLine } from '../../src/components/SessionCard';
import { SetupTips } from '../../src/components/SetupTips';
import { ErrorBanner, Footer, Loading } from '../../src/components/ui';
import { dayKey } from '../../src/lib/activity';
import { fmtPct } from '../../src/lib/format';
import { judgedShort } from '../../src/lib/recap';
import { computeStreak, restLine, ringLine, streakLine } from '../../src/lib/streak';
import { useDailyGoal } from '../../src/lib/useDailyGoal';
import { useOnFocus } from '../../src/lib/useOnFocus';
import { MARGIN, colors, font, maxContentWidth, space } from '../../src/theme';

function openSession(s: SessionSummary) {
  if (s.status === 'uploaded' || s.status === 'preview_ready') router.navigate(`/session/${s.id}/hoop`);
  else if (s.status === 'queued' || s.status === 'processing') router.navigate(`/session/${s.id}/processing`);
  else router.navigate(`/session/${s.id}`);
}

export default function Home() {
  useCaptureRecovery();
  const { user } = useAuth();
  const [sessions, setSessions] = useState<SessionSummary[] | null>(null);
  const [summary, setSummary] = useState<MeSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [goal] = useDailyGoal();
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  /** Counts finished loads, also failed ones, so one lost answer does not end the refreshing below. */
  const [loads, setLoads] = useState(0);

  const load = useCallback(async () => {
    try {
      const [s, m] = await Promise.all([api.sessions(), api.summary(goal).catch(() => null)]);
      setSessions(s.sessions);
      setSummary(m);
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoads((n) => n + 1);
    }
  }, [goal]);

  useOnFocus(load);

  // While something is processing, refresh the feed every 5 s.
  useEffect(() => {
    const busy = sessions?.some((s) => ['uploaded', 'queued', 'processing'].includes(s.status));
    if (timer.current) clearTimeout(timer.current);
    if (busy) timer.current = setTimeout(() => void load(), 5000);
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [sessions, loads, load]);

  const onRefresh = async () => {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  };

  const list = sessions ?? [];
  const now = new Date();
  const local = computeStreak(list, goal, now);
  // The server counts the same way; its numbers win when it sends them, so every screen agrees with it.
  const fromServer = summary?.rest_days !== undefined;
  const streak = {
    ...local,
    days: fromServer ? summary!.streak_days : local.days,
    bank: fromServer ? summary!.rest_days! : local.bank,
    best: fromServer && summary!.best_streak !== undefined ? summary!.best_streak : local.best,
    keptToday: fromServer && summary!.streak_kept_today !== undefined ? summary!.streak_kept_today : local.keptToday,
  };
  const waiting = list.find((x) => x.status === 'done' && (x.stats?.to_review ?? 0) > 0) ?? null;
  const unfinished = list.find((x) => x.status === 'uploaded' || x.status === 'preview_ready') ?? null;
  const last = list.find((x) => x.status === 'done' && x.stats) ?? null;
  const isNew = sessions !== null && list.length === 0;
  const dateLine = now.toLocaleDateString(undefined, { weekday: 'long', month: 'short', day: 'numeric' });
  const week = Array.from({ length: 7 }, (_, i) => local.states.get(dayKey(new Date(now.getFullYear(), now.getMonth(), now.getDate() - i))));
  const weekDays = week.filter((s) => s === 'goal' || s === 'shot').length;

  const record: DockAction = { testID: 'home-new-session', title: 'Record session', icon: 'videocam-outline', onPress: () => router.push('/new') };
  const trySample: DockAction = { testID: 'home-sample', title: 'Try a sample session', onPress: () => router.push('/sample') };
  const n = waiting?.stats?.to_review ?? 0;
  const primary: DockAction = waiting
    ? { testID: 'home-review', title: `Review ${n} ${n === 1 ? 'shot' : 'shots'}`, onPress: () => router.navigate(`/session/${waiting.id}/review`) }
    : unfinished
      ? { testID: 'home-continue', title: 'Find the rim', onPress: () => openSession(unfinished) }
      : record;
  const secondary = primary !== record ? record : isNew ? trySample : undefined;
  const judged = last?.stats ? last.stats.made + last.stats.missed : 0;

  return (
    <SafeAreaView style={styles.safe} edges={['top']} testID="screen-home">
      <ScrollView
        style={{ flex: 1 }}
        contentContainerStyle={{ alignItems: 'center' }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={colors.textMuted} />}
      >
        <View style={styles.column}>
          <ScreenHead over={dateLine} title="Today" right={<Avatar name={user?.display_name || user?.email || ''} onPress={() => router.navigate('/profile')} />} />
          <ErrorBanner message={error} />
          <View style={{ marginTop: 14 }}>
            <GoalRing attempts={local.today} goal={goal} testID="home-goal" numberTestID="today-attempts" />
          </View>
          <Text style={[font.body, styles.ringLine]} testID="home-ring-line">
            {ringLine({ keptToday: streak.keptToday, today: local.today }, goal)}
          </Text>

          <View style={styles.stats}>
            <StatCell testID="home-streak" icon="flame-outline" accent={streak.days > 0} value={streak.days} word="day streak" line={streakLine(streak)} />
            <StatCell testID="home-rest" index={1} icon="flag-outline" value={streak.bank} word={streak.bank === 1 ? 'rest day banked' : 'rest days banked'} line={restLine(streak)} />
          </View>

          <View style={styles.weekHead}>
            <Text style={font.tiny}>Last 7 days</Text>
            <Text style={font.tiny} testID="home-week-count">
              {weekDays} of 7 days
            </Text>
          </View>
          <WeekStrip states={local.states} now={now} testID="home-week" />

          {last?.stats ? (
            <View style={{ marginTop: space.lg }}>
              <LastRow testID="home-last" when={whenLine(last.created_at, now)} line={judgedShort(last.stats.made, judged)} pct={judged ? fmtPct(last.stats.make_pct) : undefined} onPress={() => openSession(last)} />
            </View>
          ) : null}

          {isNew ? (
            <View testID="home-empty" style={{ marginTop: space.xl }}>
              <SetupTips />
            </View>
          ) : null}

          {sessions === null && !error ? <Loading /> : null}

          {list.length > 0 ? (
            <View style={{ marginTop: space.xl }}>
              <View style={styles.listHead}>
                <Text style={font.h2} accessibilityRole="header">Sessions</Text>
                <Pressable testID="home-refresh" accessibilityRole="button" accessibilityLabel="Refresh" onPress={onRefresh} style={styles.refresh}>
                  <Ionicons name="refresh" size={20} color={colors.textMuted} />
                </Pressable>
              </View>
              {list.map((x, i) => (
                <SessionCard key={x.id} s={x} index={i} onPress={() => openSession(x)} />
              ))}
            </View>
          ) : null}

          {summary && summary.sessions > 0 ? (
            <Text testID="home-summary" style={[font.small, { marginTop: space.lg }]}>
              All time: {summary.sessions} {summary.sessions === 1 ? 'session' : 'sessions'} · {summary.attempts} shots
              {summary.made + summary.missed ? ` · ${summary.made} of ${summary.made + summary.missed} judged went in (${fmtPct(summary.make_pct)})` : ''}
            </Text>
          ) : null}
        </View>
      </ScrollView>
      <Footer>
        <Actions primary={primary} secondary={secondary} />
      </Footer>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  column: { width: '100%', maxWidth: maxContentWidth, paddingHorizontal: MARGIN, paddingBottom: space.xl },
  ringLine: { textAlign: 'center', marginTop: 18 },
  stats: { flexDirection: 'row', gap: 12, marginTop: 20 },
  weekHead: { flexDirection: 'row', justifyContent: 'space-between', marginTop: 22, marginBottom: 6 },
  listHead: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  refresh: { width: 48, height: 48, alignItems: 'flex-end', justifyContent: 'center' },
});
