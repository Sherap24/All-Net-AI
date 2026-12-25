import { Ionicons } from '@expo/vector-icons';
import React, { useCallback, useState } from 'react';
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { ApiError, api } from '../../src/api/client';
import type { MeSummary, SessionSummary, TrendsResponse } from '../../src/api/types';
import { LineChart, THIN, type RatePoint } from '../../src/components/LineChart';
import { DayCircle, dayLabel } from '../../src/components/score/Days';
import { ErrorBanner, Loading, LockedCard } from '../../src/components/ui';
import { dayKey, monthGrid } from '../../src/lib/activity';
import { fmtPct } from '../../src/lib/format';
import { computeStreak, type DayState } from '../../src/lib/streak';
import { useDailyGoal } from '../../src/lib/useDailyGoal';
import { useOnFocus } from '../../src/lib/useOnFocus';
import { MARGIN, colors, font, maxContentWidth, space, tnum } from '../../src/theme';

const DOW = ['M', 'T', 'W', 'T', 'F', 'S', 'S'];
const short = (d: Date) => d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });

/**
 * The month: filled volt means the ring was closed, an outline means the streak was kept, dashed means a rest day.
 * The current streak is a band behind its dates.
 */
function MonthCalendar({ year, month, states, run, now }: { year: number; month: number; states: Map<string, DayState>; run: Set<string>; now: Date }) {
  const cells = monthGrid(year, month);
  while (cells.length % 7) cells.push(null);
  const todayKey = dayKey(now);
  return (
    <View testID="progress-calendar" style={{ marginTop: 14 }}>
      <View style={styles.grid}>
        {DOW.map((d, i) => (
          <Text key={`h${i}`} style={[font.tiny, styles.calh]}>{d}</Text>
        ))}
      </View>
      <View style={styles.grid}>
        {cells.map((d, i) => {
          if (!d) return <View key={`b${i}`} style={styles.cell} />;
          const k = dayKey(d);
          const future = d > now && k !== todayKey;
          const st: DayState | 'future' = future ? 'future' : states.get(k) ?? 'none';
          const inRun = run.has(k);
          const col = i % 7;
          const prev = new Date(d.getFullYear(), d.getMonth(), d.getDate() - 1);
          const next = new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1);
          const startsRun = inRun && (col === 0 || !run.has(dayKey(prev)));
          const endsRun = inRun && (col === 6 || !run.has(dayKey(next)));
          return (
            <View key={k} style={styles.cell} accessible accessibilityLabel={dayLabel(d, st)}>
              {inRun ? (
                <View
                  style={[
                    styles.band,
                    startsRun && { borderTopLeftRadius: 24, borderBottomLeftRadius: 24, left: 2 },
                    endsRun && { borderTopRightRadius: 24, borderBottomRightRadius: 24, right: 2 },
                  ]}
                />
              ) : null}
              <DayCircle date={d} state={st === 'open' ? 'none' : st} today={k === todayKey} size={38} />
            </View>
          );
        })}
      </View>
      <View style={styles.legend} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
        <View style={styles.key}><View style={[styles.lg, { backgroundColor: colors.accent }]} /><Text style={font.small}>Ring closed</Text></View>
        <View style={styles.key}><View style={[styles.lg, { borderWidth: 1.5, borderColor: colors.outline }]} /><Text style={font.small}>Shot</Text></View>
        <View style={styles.key}><View style={[styles.lg, { borderWidth: 1.5, borderColor: colors.outline, borderStyle: 'dashed' }]} /><Text style={font.small}>Rest day</Text></View>
      </View>
    </View>
  );
}

function Total({ value, label, testID }: { value: string; label: string; testID?: string }) {
  return (
    <View style={{ flex: 1, gap: 2 }} testID={testID}>
      <Text style={[font.d3, tnum]} maxFontSizeMultiplier={1.2}>{value}</Text>
      <Text style={font.small}>{label}</Text>
    </View>
  );
}

function Record({ label, value, sub, testID }: { label: string; value: string; sub?: string; testID?: string }) {
  return (
    <View style={styles.rec} testID={testID} accessible accessibilityLabel={`${label}: ${value}${sub ? `, ${sub}` : ''}`}>
      <View style={{ flex: 1 }}>
        <Text style={font.bodyStrong}>{label}</Text>
        {sub ? <Text style={font.small}>{sub}</Text> : null}
      </View>
      <Text style={[font.d3, tnum]} maxFontSizeMultiplier={1.2}>{value}</Text>
    </View>
  );
}

export default function Trends() {
  const [data, setData] = useState<TrendsResponse | null>(null);
  const [summary, setSummary] = useState<MeSummary | null>(null);
  const [sessions, setSessions] = useState<SessionSummary[] | null>(null);
  const [locked, setLocked] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [goal] = useDailyGoal();
  const now = new Date();
  const [shown, setShown] = useState({ year: now.getFullYear(), month: now.getMonth() });

  const load = useCallback(async () => {
    try {
      const [sum, list] = await Promise.all([api.summary(goal).catch(() => null), api.sessions().catch(() => null)]);
      setSummary(sum);
      if (list) setSessions(list.sessions);
      const t = await api.trends(60);
      setData(t);
      setLocked(false);
      setError(null);
    } catch (e) {
      if (e instanceof ApiError && e.isProRequired) setLocked(true);
      else setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [goal]);

  useOnFocus(load);

  const list = sessions ?? [];
  const streak = computeStreak(list, goal, now);
  const days = summary?.rest_days !== undefined ? summary.streak_days : streak.days;
  // The current streak, as a band behind its dates.
  const run = new Set<string>();
  for (let i = 0; i < days; i++) {
    const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() - i - (streak.keptToday ? 0 : 1));
    run.add(dayKey(d));
  }
  if (streak.keptToday && days) run.add(dayKey(now));

  const inMonth = list.filter((s) => {
    const d = new Date(s.created_at);
    return s.stats && d.getFullYear() === shown.year && d.getMonth() === shown.month;
  });
  const monthShots = inMonth.reduce((n, s) => n + (s.stats?.attempts ?? 0), 0);
  const monthDays = new Set(inMonth.filter((s) => (s.stats?.attempts ?? 0) > 0).map((s) => dayKey(new Date(s.created_at)))).size;

  // Make rate by day, from the trend points (Pro), last 12 days shot.
  const byDay = new Map<string, RatePoint & { key: string }>();
  for (const p of data?.points ?? []) {
    const d = new Date(p.date);
    if (isNaN(d.getTime())) continue;
    const k = dayKey(d);
    const prev = byDay.get(k) ?? { key: k, label: short(d), made: 0, judged: 0 };
    byDay.set(k, { ...prev, made: prev.made + p.made, judged: prev.judged + p.made + p.missed });
  }
  const rate = [...byDay.values()].filter((p) => p.judged > 0).sort((a, b) => a.key.localeCompare(b.key)).slice(-12);

  const judgedSessions = list.filter((s) => s.stats && s.stats.made + s.stats.missed >= 20);
  const best = judgedSessions.reduce<SessionSummary | null>((m, s) => ((s.stats?.make_pct ?? -1) > (m?.stats?.make_pct ?? -1) ? s : m), null);
  const mostMakes = list.reduce<SessionSummary | null>((m, s) => ((s.stats?.made ?? 0) > (m?.stats?.made ?? 0) ? s : m), null);
  const mostShots = list.reduce((m, s) => Math.max(m, s.stats?.attempts ?? 0), 0);
  const totalMade = list.reduce((m, s) => m + (s.stats?.made ?? 0), 0);
  const totalShots = list.reduce((m, s) => m + (s.stats?.attempts ?? 0), 0);
  const bestStreak = summary?.best_streak ?? streak.best;
  const monthName = new Date(shown.year, shown.month, 1).toLocaleDateString(undefined, { month: 'long', ...(shown.year !== now.getFullYear() ? { year: 'numeric' } : {}) });
  const atNow = shown.year === now.getFullYear() && shown.month === now.getMonth();
  const step = (by: number) => setShown(({ year, month }) => ({ year: new Date(year, month + by, 1).getFullYear(), month: new Date(year, month + by, 1).getMonth() }));

  return (
    <SafeAreaView style={styles.safe} edges={['top']} testID="screen-trends">
      <ScrollView
        style={{ flex: 1 }}
        contentContainerStyle={{ alignItems: 'center' }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} tintColor={colors.textMuted} />}
      >
        <View style={styles.column}>
          <View style={styles.head}>
            <Text style={[font.title, { flex: 1 }]} accessibilityRole="header">Progress</Text>
            <Pressable testID="progress-prev" accessibilityRole="button" accessibilityLabel="Previous month" onPress={() => step(-1)} style={styles.nav}>
              <Ionicons name="chevron-back" size={20} color={colors.text} />
            </Pressable>
            <Text style={[font.body, { minWidth: 96, textAlign: 'center' }]} testID="progress-month">{monthName}</Text>
            <Pressable testID="progress-next" accessibilityRole="button" accessibilityLabel="Next month" accessibilityState={{ disabled: atNow }} disabled={atNow} onPress={() => step(1)} style={[styles.nav, atNow && { opacity: 0.35 }]}>
              <Ionicons name="chevron-forward" size={20} color={colors.text} />
            </Pressable>
          </View>

          <View style={styles.tri}>
            <Total value={String(monthDays)} label="days shot" testID="progress-days" />
            <Total value={monthShots.toLocaleString()} label="shots" testID="progress-shots" />
            <Total value={String(days)} label="day streak" testID="progress-streak" />
          </View>

          <ErrorBanner message={error} />
          <MonthCalendar year={shown.year} month={shown.month} states={streak.states} run={run} now={now} />

          {loading ? <Loading /> : null}

          <View style={{ marginTop: space.xl }}>
            <View style={styles.sectionHead}>
              <Text style={font.h2} accessibilityRole="header">Make rate</Text>
              <Text style={font.small}>Judged shots, last {Math.max(rate.length, 1)} {rate.length === 1 ? 'day' : 'days'} shot</Text>
            </View>
            {locked ? <LockedCard title="Make rate over time" description="See your make rate day by day, always with how many shots were judged." testID="trends-locked" /> : null}
            {data ? (
              <View testID="trends-chart" style={{ marginTop: space.sm }}>
                <LineChart points={rate} testID="trends-line" />
                {rate.length ? <Text style={[font.small, { marginTop: space.sm }]}>Hollow point: under {THIN} judged shots. Can't-tell shots are left out.</Text> : null}
              </View>
            ) : null}
          </View>

          {list.length ? (
            <View testID="progress-records" style={{ marginTop: space.xl }}>
              <Text style={[font.h2, { marginBottom: space.sm }]} accessibilityRole="header">Records</Text>
              <Record
                label="Longest streak"
                value={`${bestStreak} ${bestStreak === 1 ? 'day' : 'days'}`}
                sub={streak.bestRange && streak.best === bestStreak ? `${short(new Date(`${streak.bestRange[0]}T12:00:00`))} to ${short(new Date(`${streak.bestRange[1]}T12:00:00`))}` : undefined}
              />
              <Record label="Most makes in a session" value={String(mostMakes?.stats?.made ?? 0)} sub={mostMakes?.stats?.made ? short(new Date(mostMakes.created_at)) : undefined} />
              <Record
                label="Best session"
                value={best ? fmtPct(best.stats?.make_pct) : '–'}
                sub={best ? `${best.stats?.made} of ${(best.stats?.made ?? 0) + (best.stats?.missed ?? 0)} judged, ${short(new Date(best.created_at))}` : 'Needs 20 judged shots in one session'}
              />
              <Record label="Most shots in a session" value={String(mostShots)} />
              <Record label="Total makes" value={totalMade.toLocaleString()} sub={`${totalShots.toLocaleString()} shots taken`} testID="progress-total-makes" />
            </View>
          ) : null}
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  column: { width: '100%', maxWidth: maxContentWidth, paddingHorizontal: MARGIN, paddingBottom: space.xxl },
  head: { flexDirection: 'row', alignItems: 'center', minHeight: 72, paddingTop: 8 },
  nav: { width: 48, height: 48, alignItems: 'center', justifyContent: 'center' },
  tri: { flexDirection: 'row', gap: 12, paddingBottom: 16, borderBottomWidth: 1, borderColor: colors.border, marginTop: space.sm },
  grid: { flexDirection: 'row', flexWrap: 'wrap' },
  calh: { width: `${100 / 7}%`, textAlign: 'center', paddingBottom: 4 },
  cell: { width: `${100 / 7}%`, height: 52, alignItems: 'center', justifyContent: 'center' },
  band: { position: 'absolute', left: 0, right: 0, top: 2, bottom: 2, backgroundColor: colors.surface },
  legend: { flexDirection: 'row', flexWrap: 'wrap', columnGap: 18, rowGap: 6, marginTop: 12 },
  key: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  lg: { width: 14, height: 14, borderRadius: 7 },
  sectionHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'baseline', flexWrap: 'wrap', gap: 8 },
  rec: { flexDirection: 'row', alignItems: 'center', gap: 12, minHeight: 64, borderBottomWidth: 1, borderColor: colors.border, paddingVertical: 8 },
});

