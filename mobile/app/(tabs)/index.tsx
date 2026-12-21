import { Ionicons } from '@expo/vector-icons';
import { router } from 'expo-router';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Pressable, RefreshControl, StyleSheet, Text, View } from 'react-native';
import { api } from '../../src/api/client';
import type { MeSummary, SessionSummary } from '../../src/api/types';
import { Bounce } from '../../src/components/Bounce';
import { SessionCard } from '../../src/components/SessionCard';
import { SetupTips } from '../../src/components/SetupTips';
import { Button, Card, ErrorBanner, Loading, Screen, SectionTitle, Stat } from '../../src/components/ui';
import { useAuth } from '../../src/auth/AuthContext';
import { dayKey, totalsByDay, weekOf } from '../../src/lib/activity';
import { useDailyGoal } from '../../src/lib/useDailyGoal';
import { fmtPct } from '../../src/lib/format';
import { useOnFocus } from '../../src/lib/useOnFocus';
import { colors, display, font, radius, space } from '../../src/theme';

function openSession(s: SessionSummary) {
  if (s.status === 'uploaded' || s.status === 'preview_ready') router.push(`/session/${s.id}/hoop`);
  else if (s.status === 'queued' || s.status === 'processing') router.push(`/session/${s.id}/processing`);
  else router.push(`/session/${s.id}`);
}

const DOW = ['M', 'T', 'W', 'T', 'F', 'S', 'S'];

export function StreakPill({ days, testID }: { days: number; testID?: string }) {
  return (
    <View style={styles.streak} testID={testID} accessible accessibilityLabel={`${days} day streak`}>
      <Ionicons name="flame" size={18} color={colors.streak} />
      <Text style={styles.streakText}>{days}</Text>
    </View>
  );
}

function WeekStrip({ shotDays }: { shotDays: Set<string> }) {
  const today = new Date();
  const todayKey = dayKey(today);
  const daysHit = weekOf(today).filter((d) => shotDays.has(dayKey(d))).length;
  return (
    <View style={{ marginBottom: space.lg }}>
      <View style={styles.weekHead}>
        <Text style={font.label}>This week</Text>
        <Text style={styles.weekCount} testID="home-week-count">
          {daysHit} of 7 days
        </Text>
      </View>
      <View style={styles.week} testID="home-week">
        {weekOf(today).map((d, i) => {
          const k = dayKey(d);
          const hit = shotDays.has(k);
          const isToday = k === todayKey;
          const future = d > today && !isToday;
          return (
            <View key={k} style={{ alignItems: 'center', gap: 6 }} accessible accessibilityLabel={`${d.toDateString()}${hit ? ', shot' : ''}`}>
              <Text style={styles.dow}>{DOW[i]}</Text>
              <View style={[styles.day, hit && styles.dayHit, isToday && !hit && styles.dayToday, future && styles.dayFuture]}>
                {hit ? (
                  <Ionicons name="checkmark" size={18} color={colors.onAccent} />
                ) : (
                  <Text style={[styles.dayNum, future && { color: colors.textFaint }]}>{d.getDate()}</Text>
                )}
              </View>
            </View>
          );
        })}
      </View>
    </View>
  );
}

function GoalCard({ shots, goal }: { shots: number; goal: number }) {
  const segs = 10;
  const filled = Math.min(segs, Math.floor((shots / goal) * segs));
  const done = shots >= goal;
  return (
    <Card testID="home-goal" style={{ gap: space.md }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
        <Text style={font.label}>Today's goal</Text>
        <Text style={{ color: colors.streak, fontSize: 12, fontWeight: '700' }}>{done ? 'Streak safe' : 'Keeps your streak'}</Text>
      </View>
      <Text style={styles.goalTitle}>{done ? 'Goal done' : `Take ${goal} shots`}</Text>
      <View style={{ flexDirection: 'row', gap: 4 }} accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: goal, now: Math.min(shots, goal) }}>
        {Array.from({ length: segs }, (_, i) => (
          <View key={i} style={[styles.seg, i < filled && { backgroundColor: colors.accent }]} />
        ))}
      </View>
      <Text style={font.small}>{shots === 0 ? 'Nothing logged yet today.' : `${shots} of ${goal} shots logged today`}</Text>
    </Card>
  );
}

export default function Home() {
  const { user } = useAuth();
  const [sessions, setSessions] = useState<SessionSummary[] | null>(null);
  const [summary, setSummary] = useState<MeSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [goal] = useDailyGoal();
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
  const byDay = totalsByDay(sessions ?? []);
  const todayShots = byDay.get(dayKey(new Date()))?.attempts ?? 0;
  const dateLine = new Date().toLocaleDateString(undefined, { weekday: 'long', month: 'short', day: 'numeric' });

  return (
    <Screen
      testID="screen-home"
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={colors.accent} />}
    >
      <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: space.lg }}>
        <View style={{ flex: 1 }}>
          <Text style={font.small}>{first ? `${dateLine} · Hey ${first}` : dateLine}</Text>
          <Text style={font.h1}>Let's get shots up</Text>
        </View>
        <StreakPill days={summary?.streak_days ?? 0} testID="home-streak" />
      </View>

      <WeekStrip shotDays={new Set(byDay.keys())} />

      <GoalCard shots={todayShots} goal={goal} />

      <Button
        testID="home-new-session"
        title="Start a session"
        icon="videocam"
        onPress={() => router.push('/new')}
        style={{ marginTop: space.lg, minHeight: 64 }}
      />

      <ErrorBanner message={error} />

      {summary && summary.sessions > 0 ? (
        <Card testID="home-summary" style={{ marginTop: space.lg }}>
          <Text style={[font.label, { marginBottom: space.sm }]}>All time</Text>
          <View style={{ flexDirection: 'row' }}>
            <Stat label="Sessions" value={String(summary.sessions)} />
            <Stat label="Shots" value={String(summary.attempts)} />
            <Stat label="Make %" value={fmtPct(summary.make_pct)} color={colors.accent} />
          </View>
        </Card>
      ) : null}

      {sessions === null && !error ? <Loading /> : null}

      {sessions && sessions.length === 0 ? (
        <View testID="home-empty" style={{ marginTop: space.lg }}>
          <Card style={{ alignItems: 'center', paddingVertical: space.xl, marginBottom: space.lg }}>
            <Bounce pose="idle" size={120} />
            <Text style={[font.h2, { marginTop: space.md }]}>No sessions yet</Text>
            <Text style={[font.small, { textAlign: 'center', marginTop: space.xs, marginBottom: space.lg }]}>
              Prop your phone up, shoot, and upload the video. We'll count every shot.
            </Text>
            <Button testID="home-record-first" title="Record your first session" icon="videocam" small onPress={() => router.push('/new')} />
          </Card>
          <SetupTips />
        </View>
      ) : null}

      {sessions && sessions.length > 0 ? (
        <>
          <SectionTitle
            right={
              <Pressable testID="home-refresh" accessibilityRole="button" accessibilityLabel="Refresh" onPress={onRefresh} hitSlop={10}>
                <Ionicons name="refresh" size={20} color={colors.textMuted} />
              </Pressable>
            }
          >
            Recent sessions
          </SectionTitle>
          {sessions.map((s, i) => (
            <SessionCard key={s.id} s={s} index={i} onPress={() => openSession(s)} />
          ))}
        </>
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  streak: { flexDirection: 'row', alignItems: 'center', gap: 6, backgroundColor: '#171B20', borderRadius: radius.pill, paddingHorizontal: 12, paddingVertical: 8 },
  streakText: { fontFamily: display.heavy, fontSize: 20, lineHeight: 22, color: colors.streak },
  week: { flexDirection: 'row', justifyContent: 'space-between' },
  weekHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: space.sm },
  weekCount: { color: colors.streak, fontSize: 13, fontWeight: '700' },
  dow: { fontSize: 11, fontWeight: '700', color: colors.textMuted },
  day: { width: 36, height: 36, borderRadius: 18, backgroundColor: colors.surface, alignItems: 'center', justifyContent: 'center' },
  dayHit: { backgroundColor: colors.accent },
  dayToday: { backgroundColor: 'transparent', borderWidth: 2, borderStyle: 'dashed', borderColor: colors.accent },
  dayFuture: { backgroundColor: colors.surface },
  dayNum: { fontSize: 14, fontWeight: '700', color: colors.text },
  goalTitle: { fontFamily: display.heavy, fontSize: 40, lineHeight: 40, color: colors.text, textTransform: 'uppercase' },
  seg: { flex: 1, height: 10, borderRadius: 3, backgroundColor: colors.border },
});
