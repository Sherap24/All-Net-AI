import { Ionicons } from '@expo/vector-icons';
import { router } from 'expo-router';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { api } from '../../src/api/client';
import { resolveMediaUrl } from '../../src/api/config';
import type { MeSummary, SessionSummary } from '../../src/api/types';
import { useCaptureRecovery } from '../../src/components/capture/useCaptureRecovery';
import { ActionDock, type DockAction } from '../../src/components/court/ActionDock';
import { CourtToday } from '../../src/components/court/CourtToday';
import { SkyStatusBar } from '../../src/components/court/SkyStatusBar';
import { SessionCard } from '../../src/components/SessionCard';
import { SetupTips } from '../../src/components/SetupTips';
import { ErrorBanner, Loading, SectionTitle, Stat } from '../../src/components/ui';
import { dayKey, totalsByDay, weekOf } from '../../src/lib/activity';
import { fmtDate, fmtPct } from '../../src/lib/format';
import { useDailyGoal } from '../../src/lib/useDailyGoal';
import { useOnFocus } from '../../src/lib/useOnFocus';
import { TAB_BAR_HEIGHT, colors, font, maxContentWidth, space } from '../../src/theme';

const todayKey = () => dayKey(new Date());

function openSession(s: SessionSummary) {
  if (s.status === 'uploaded' || s.status === 'preview_ready') router.navigate(`/session/${s.id}/hoop`);
  else if (s.status === 'queued' || s.status === 'processing') router.navigate(`/session/${s.id}/processing`);
  else router.navigate(`/session/${s.id}`);
}

const DOW = ['M', 'T', 'W', 'T', 'F', 'S', 'S'];

function WeekStrip({ shotDays }: { shotDays: Set<string> }) {
  const today = new Date();
  const daysHit = weekOf(today).filter((d) => shotDays.has(dayKey(d))).length;
  return (
    <View>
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
          const isToday = k === todayKey();
          const future = d > today && !isToday;
          return (
            <View key={k} style={{ alignItems: 'center', gap: 6 }} accessible accessibilityLabel={`${d.toDateString()}${hit ? ', shot' : ''}`}>
              <Text style={styles.dow}>{DOW[i]}</Text>
              <View style={[styles.day, hit && styles.dayHit, isToday && !hit && styles.dayToday, future && styles.dayFuture]}>
                {hit ? (
                  <Ionicons name="checkmark" size={18} color={colors.bg} />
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

export default function Home() {
  const tabBar = TAB_BAR_HEIGHT + useSafeAreaInsets().bottom;
  useCaptureRecovery();
  const [sessions, setSessions] = useState<SessionSummary[] | null>(null);
  const [summary, setSummary] = useState<MeSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [goal] = useDailyGoal();
  const [atTop, setAtTop] = useState(true);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  /** Counts finished loads, also failed ones, so one lost answer does not end the refreshing below. */
  const [loads, setLoads] = useState(0);

  const load = useCallback(async () => {
    try {
      const [s, m] = await Promise.all([api.sessions(), api.summary().catch(() => null)]);
      setSessions(s.sessions);
      setSummary(m);
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoads((n) => n + 1);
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
  }, [sessions, loads, load]);

  const onRefresh = async () => {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  };

  const byDay = totalsByDay(sessions ?? []);
  const attempts = byDay.get(todayKey())?.attempts ?? 0;
  const list = sessions ?? [];
  const today = list.filter((x) => x.status === 'done' && x.stats && dayKey(new Date(x.created_at)) === todayKey());
  const sum = (k: 'made' | 'missed' | 'judged' | 'to_review') => today.reduce((n, x) => n + (x.stats?.[k] ?? 0), 0);
  const judged = sum('judged');
  const waiting = list.find((x) => x.status === 'done' && (x.stats?.to_review ?? 0) > 0) ?? null;
  const unfinished = list.find((x) => x.status === 'uploaded' || x.status === 'preview_ready') ?? null;
  const isNew = sessions !== null && list.length === 0;
  const thumb = waiting ? resolveMediaUrl(waiting.thumbnail_url) : null;
  const dateLine = new Date().toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' });
  const streak = summary?.streak_days;

  const record: DockAction = { testID: 'home-new-session', title: isNew ? 'Record a workout' : list.length ? 'Start another workout' : 'Record a workout', onPress: () => router.push('/new') };
  const trySample: DockAction = { testID: 'home-sample', title: 'Try a sample workout', onPress: () => router.push('/sample') };
  const n = waiting?.stats?.to_review ?? 0;
  const primary: DockAction = waiting
    ? { testID: 'home-review', title: `Review ${n} ${n === 1 ? 'shot' : 'shots'}`, onPress: () => router.navigate(`/session/${waiting.id}/review`) }
    : unfinished
      ? { testID: 'home-continue', title: 'Find the rim', onPress: () => openSession(unfinished) }
      : record;
  const secondary = primary !== record ? record : isNew ? trySample : undefined;

  const summaryLine = error && sessions === null ? "Can't load your sessions" : judged ? `${fmtPct((100 * sum('made')) / judged)} on ${judged} judged` : attempts ? 'No shots judged yet.' : isNew ? 'No workouts yet' : 'Nothing logged yet today';
  const detail = attempts
    ? `${sum('made')} ${sum('made') === 1 ? 'make' : 'makes'}, ${sum('missed')} ${sum('missed') === 1 ? 'miss' : 'misses'}, ${sum('to_review')} pending`
    : isNew
      ? 'Prop your phone up, shoot, then watch it back.'
      : waiting
        ? `From ${fmtDate(waiting.created_at)}`
        : undefined;

  return (
    <ScrollView
      testID="screen-home"
      style={{ flex: 1, backgroundColor: colors.bg }}
      contentContainerStyle={{ alignItems: 'center' }}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={colors.onSky} />}
      scrollEventThrottle={100}
      onScroll={(e) => setAtTop(e.nativeEvent.contentOffset.y < 260)}
    >
      <SkyStatusBar sky={atTop} />
      <CourtToday
        attempts={attempts}
        goal={goal}
        goalTestID="home-goal"
        reserve={tabBar}
        left={<Text style={styles.date} maxFontSizeMultiplier={1.4}>{dateLine}</Text>}
        right={
          streak ? (
            <Text style={styles.streak} testID="home-streak" maxFontSizeMultiplier={1.4}>{streak} day streak</Text>
          ) : null
        }
        summary={summaryLine}
        detail={detail}
      >
        <ActionDock still={thumb ? { source: { uri: thumb }, label: 'Next up' } : null} primary={primary} secondary={secondary} />
      </CourtToday>

      <View style={styles.below}>
        <ErrorBanner message={error} />
        <WeekStrip shotDays={new Set([...byDay].filter(([, d]) => d.attempts > 0).map(([k]) => k))} />

        {isNew ? (
          <View testID="home-empty" style={{ marginTop: space.xl }}>
            <SetupTips />
          </View>
        ) : null}

        {summary && summary.sessions > 0 ? (
          <View testID="home-summary" style={styles.totals}>
            <Stat label="Sessions" value={String(summary.sessions)} />
            <Stat label="Shots" value={String(summary.attempts)} />
            <Stat label="Make %, all time" value={fmtPct(summary.make_pct)} />
          </View>
        ) : null}

        {sessions === null && !error ? <Loading /> : null}

        {list.length > 0 ? (
          <>
            <SectionTitle
              right={
                <Pressable testID="home-refresh" accessibilityRole="button" accessibilityLabel="Refresh" onPress={onRefresh} style={styles.refresh}>
                  <Ionicons name="refresh" size={20} color={colors.textMuted} />
                </Pressable>
              }
            >
              Recent sessions
            </SectionTitle>
            {list.map((x, i) => (
              <SessionCard key={x.id} s={x} index={i} onPress={() => openSession(x)} />
            ))}
          </>
        ) : null}
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  date: { color: colors.onSky, fontSize: 16, fontWeight: '700' },
  streak: { color: colors.onSky, fontSize: 16, fontWeight: '700' },
  below: { width: '100%', maxWidth: maxContentWidth, padding: 20, paddingBottom: space.xxl * 2 },
  weekHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: space.sm },
  weekCount: { fontSize: 13, fontWeight: '700', color: colors.text },
  week: { flexDirection: 'row', justifyContent: 'space-between' },
  dow: { fontSize: 12, fontWeight: '700', color: colors.textMuted },
  day: { width: 36, height: 36, borderRadius: 18, backgroundColor: colors.surface, alignItems: 'center', justifyContent: 'center' },
  dayHit: { backgroundColor: colors.text },
  dayToday: { backgroundColor: 'transparent', borderWidth: 2, borderStyle: 'dashed', borderColor: colors.text },
  dayFuture: { backgroundColor: 'transparent' },
  dayNum: { fontSize: 14, fontWeight: '700', color: colors.text },
  totals: { flexDirection: 'row', marginTop: space.xl },
  refresh: { width: 48, height: 48, alignItems: 'flex-end', justifyContent: 'center' },
});
