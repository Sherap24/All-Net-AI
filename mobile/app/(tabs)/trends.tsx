import React, { useCallback, useState } from 'react';
import { RefreshControl, ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { ApiError, api } from '../../src/api/client';
import type { MeSummary, SessionSummary, TrendsResponse } from '../../src/api/types';
import { LineChart } from '../../src/components/LineChart';
import { PaintNumber } from '../../src/components/PaintNumber';
import { Skyline } from '../../src/components/Skyline';
import { SkyStatusBar } from '../../src/components/court/SkyStatusBar';
import { ErrorBanner, Loading, LockedCard } from '../../src/components/ui';
import { dayKey, lastDays, monthGrid, totalsByDay } from '../../src/lib/activity';
import { useDailyGoal } from '../../src/lib/useDailyGoal';
import { fmtPct } from '../../src/lib/format';
import { useOnFocus } from '../../src/lib/useOnFocus';
import { colors, display, font, maxContentWidth, space } from '../../src/theme';

const PAD = 20;
/** Height of the row of day names under the skyline. */
const NAMES = 24;
const DOW = ['M', 'T', 'W', 'T', 'F', 'S', 'S'];

/** Month at a glance: brighter days had more shots, full yellow means the daily goal was hit. */
function MonthCalendar({ sessions, goal }: { sessions: SessionSummary[]; goal: number }) {
  const now = new Date();
  const byDay = totalsByDay(sessions);
  const todayKey = dayKey(now);
  const cells = monthGrid(now.getFullYear(), now.getMonth());
  return (
    <View testID="progress-calendar">
      <View style={styles.head}>
        <Text style={font.h2}>{now.toLocaleDateString(undefined, { month: 'long' })}</Text>
        <Text style={font.small}>Brighter = more shots</Text>
      </View>
      <View style={styles.grid}>
        {DOW.map((d, i) => (
          <Text key={`h${i}`} style={[styles.cell, styles.dow]}>{d}</Text>
        ))}
        {cells.map((d, i) => {
          if (!d) return <View key={`b${i}`} style={styles.cell} />;
          const k = dayKey(d);
          const shots = byDay.get(k)?.attempts ?? 0;
          const level = shots === 0 ? 0 : shots >= goal ? 3 : shots >= goal / 2 ? 2 : 1;
          const bg = [colors.surfaceAlt, colors.accentLow, colors.accentMid, colors.accent][level];
          const fg = level >= 2 ? colors.onAccent : d > now ? colors.textFaint : colors.text;
          return (
            <View key={k} style={styles.cell} accessible accessibilityLabel={`${d.toDateString()}: ${shots} shots`}>
              <View style={[styles.dayBox, { backgroundColor: d > now ? colors.surface : bg }, k === todayKey && styles.today]}>
                <Text style={[styles.dayNum, { color: fg }]}>{d.getDate()}</Text>
              </View>
            </View>
          );
        })}
      </View>
    </View>
  );
}

function RecordTile({ label, value, sub, testID }: { label: string; value: string; sub?: string; testID?: string }) {
  return (
    <View style={styles.tile} testID={testID}>
      <Text style={styles.tileValue} numberOfLines={1} adjustsFontSizeToFit>
        {value}
      </Text>
      <Text style={styles.tileLabel}>{label}</Text>
      {sub ? <Text style={font.small}>{sub}</Text> : null}
    </View>
  );
}

/** The last two weeks as a city at golden hour: the shot count painted in the sky, one building a day. */
function TwoWeeks({ sessions, goal }: { sessions: SessionSummary[]; goal: number }) {
  const win = useWindowDimensions();
  const insets = useSafeAreaInsets();
  // Phone on its side: number on the left, city on the right.
  const wide = win.width > win.height && win.height < 560;
  const column = Math.min(win.width - insets.left - insets.right, maxContentWidth) - 2 * PAD;
  const byDay = totalsByDay(sessions);
  const days = lastDays(new Date(), 14).map((date) => ({ date, shots: byDay.get(dayKey(date))?.attempts ?? 0 }));
  const total = String(days.reduce((n, d) => n + d.shots, 0));
  const room = wide ? column * 0.42 - 116 : column - 96;
  const size = Math.min(128, room / (total.length * 0.49));
  return (
    <View style={{ width: '100%', alignItems: 'center', paddingTop: insets.top }}>
      {/* The sky stops at the street, above the day names. */}
      <View style={[StyleSheet.absoluteFill, { bottom: NAMES, backgroundColor: colors.sky }]} />
      <View style={[{ width: column, paddingTop: 12 }, wide && { flexDirection: 'row', alignItems: 'flex-end' }]}>
        <View style={wide && { width: column * 0.42, alignSelf: 'flex-start' }}>
          <Text style={styles.skyTitle} accessibilityRole="header" maxFontSizeMultiplier={1.3}>Last two weeks</Text>
          <View style={{ flexDirection: 'row' }} accessible accessibilityLabel={`${total} shots in the last two weeks`}>
            <PaintNumber testID="progress-shots" style={{ color: colors.onSky, fontSize: size, lineHeight: size * 1.2, marginTop: -size * 0.12, marginLeft: -size * 0.04 }}>{total}</PaintNumber>
            {/* Shares the number's baseline, 0.155 of the number's size above the end of its line. */}
            <Text allowFontScaling={false} style={[styles.shots, { marginBottom: size * 0.155 }]}>{total === '1' ? 'shot' : 'shots'}</Text>
          </View>
        </View>
        <Skyline testID="progress-skyline" days={days} goal={goal} width={wide ? column * 0.58 : column} />
      </View>
    </View>
  );
}

export default function Trends() {
  const [data, setData] = useState<TrendsResponse | null>(null);
  const [summary, setSummary] = useState<MeSummary | null>(null);
  const [sessions, setSessions] = useState<SessionSummary[] | null>(null);
  const [atTop, setAtTop] = useState(true);
  const [locked, setLocked] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [goal] = useDailyGoal();

  const load = useCallback(async () => {
    try {
      const [sum, list] = await Promise.all([api.summary().catch(() => null), api.sessions().catch(() => null)]);
      setSummary(sum);
      if (list) setSessions(list.sessions);
      const t = await api.trends(30);
      setData(t);
      setLocked(false);
      setError(null);
    } catch (e) {
      if (e instanceof ApiError && e.isProRequired) setLocked(true);
      else setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useOnFocus(load);

  const list = sessions ?? [];
  // API returns points in any order; show oldest → newest.
  const points = [...(data?.points ?? [])].sort((a, b) => a.date.localeCompare(b.date));
  const judged = list.filter((s) => s.stats && s.stats.made + s.stats.missed >= 5);
  const best = judged.reduce<SessionSummary | null>((m, s) => ((s.stats?.make_pct ?? -1) > (m?.stats?.make_pct ?? -1) ? s : m), null);
  const mostShots = list.reduce((m, s) => Math.max(m, s.stats?.attempts ?? 0), 0);
  const totalMade = list.reduce((m, s) => m + (s.stats?.made ?? 0), 0);
  const totalShots = list.reduce((m, s) => m + (s.stats?.attempts ?? 0), 0);
  const shortDate = (iso: string) => new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
  const first = points.find((p) => p.make_pct != null)?.make_pct;
  const last = [...points].reverse().find((p) => p.make_pct != null)?.make_pct;
  const delta = first != null && last != null && points.length > 1 ? Math.round(last - first) : null;

  const anyShots = totalShots > 0;

  return (
    <ScrollView
      testID="screen-trends"
      style={{ flex: 1, backgroundColor: colors.bg }}
      contentContainerStyle={{ alignItems: 'center' }}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} tintColor={colors.onSky} />}
      scrollEventThrottle={100}
      onScroll={(e) => setAtTop(e.nativeEvent.contentOffset.y < 260)}
    >
      <SkyStatusBar sky={atTop} />
      <TwoWeeks sessions={list} goal={goal} />
      <View style={styles.below}>
        {sessions ? (
          <Text style={[font.small, { fontSize: 14 }]} testID="progress-key">
            {anyShots ? `A building a day. Water tower: you hit ${goal}.` : 'Record a workout and your first building goes up.'}
          </Text>
        ) : null}
        <ErrorBanner message={error} />
        {loading ? <Loading /> : null}

        {locked ? <LockedCard title="Make % over time" description="See your make % session by session and spot what's improving." testID="trends-locked" /> : null}

        {data ? (
          <View testID="trends-chart">
            <View style={styles.head}>
              <Text style={font.h2}>Make rate</Text>
              {last != null ? (
                <Text style={styles.big}>
                  {fmtPct(last)}
                  {delta ? <Text style={styles.delta}>{`  ${delta > 0 ? 'up' : 'down'} ${Math.abs(delta)}`}</Text> : null}
                </Text>
              ) : null}
            </View>
            <LineChart values={points.map((p) => p.make_pct)} testID="trends-line" />
            {last != null ? <Text style={[font.small, { marginTop: space.sm }]}>Each point is a session. Shots nobody has called yet are left out.</Text> : null}
          </View>
        ) : null}

        {list.length ? (
          <View testID="progress-records" style={styles.tiles}>
            <RecordTile label="Best session" value={best ? fmtPct(best.stats?.make_pct) : '–'} sub={best ? `${best.stats?.made} of ${(best.stats?.made ?? 0) + (best.stats?.missed ?? 0)}, ${shortDate(best.created_at)}` : 'Needs 5 called shots'} />
            <RecordTile label="Most shots in a session" value={mostShots ? String(mostShots) : '–'} />
            <RecordTile label="Current streak" value={`${summary?.streak_days ?? 0} ${(summary?.streak_days ?? 0) === 1 ? 'day' : 'days'}`} sub={`Goal: ${goal} shots a day`} />
            <RecordTile label="Total makes" value={totalMade.toLocaleString()} sub={`${totalShots.toLocaleString()} shots taken`} testID="progress-total-makes" />
          </View>
        ) : null}

        {anyShots ? <MonthCalendar sessions={list} goal={goal} /> : null}
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  grid: { flexDirection: 'row', flexWrap: 'wrap' },
  cell: { width: `${100 / 7}%`, padding: 2.5, alignItems: 'stretch' },
  dow: { textAlign: 'center', fontSize: 11, fontWeight: '700', color: colors.textMuted, paddingBottom: 6 },
  dayBox: { height: 34, borderRadius: 2, alignItems: 'center', justifyContent: 'center' },
  today: { borderWidth: 2, borderStyle: 'dashed', borderColor: colors.accent },
  dayNum: { fontSize: 12, fontWeight: '700' },
  below: { width: '100%', maxWidth: maxContentWidth, paddingHorizontal: PAD, paddingTop: 10, paddingBottom: space.xxl, gap: space.xl },
  head: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: space.sm },
  skyTitle: { fontFamily: display.heavy, fontSize: 26, lineHeight: 30, color: colors.onSky, textTransform: 'uppercase' },
  shots: { fontFamily: display.heavy, fontSize: 34, lineHeight: 40, color: colors.onSky, textTransform: 'uppercase', alignSelf: 'flex-end', marginLeft: 8, includeFontPadding: false },
  big: { fontFamily: display.heavy, fontSize: 30, lineHeight: 34, color: colors.accent },
  delta: { fontFamily: display.bold, fontSize: 18, color: colors.textMuted, textTransform: 'uppercase' },
  tiles: { flexDirection: 'row', flexWrap: 'wrap', columnGap: PAD, rowGap: space.md },
  tile: { flexBasis: '40%', flexGrow: 1, borderTopWidth: 1, borderColor: colors.border, paddingTop: 10 },
  tileValue: { fontFamily: display.heavy, fontSize: 34, lineHeight: 38, color: colors.text, textTransform: 'uppercase' },
  tileLabel: { fontSize: 14, fontWeight: '600', color: colors.text },
});
