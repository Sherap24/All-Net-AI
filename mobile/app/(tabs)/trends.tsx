import React, { useCallback, useState } from 'react';
import { RefreshControl, StyleSheet, Text, View } from 'react-native';
import { ApiError, api } from '../../src/api/client';
import type { MeSummary, SessionSummary, TrendsResponse } from '../../src/api/types';
import { LineChart } from '../../src/components/LineChart';
import { Card, ErrorBanner, Loading, LockedCard, Screen, SectionTitle } from '../../src/components/ui';
import { dayKey, monthGrid, totalsByDay } from '../../src/lib/activity';
import { useDailyGoal } from '../../src/lib/useDailyGoal';
import { fmtPct } from '../../src/lib/format';
import { useOnFocus } from '../../src/lib/useOnFocus';
import { colors, display, font, radius, space } from '../../src/theme';

const DOW = ['M', 'T', 'W', 'T', 'F', 'S', 'S'];

/** Month at a glance: brighter days had more shots, full yellow means the daily goal was hit. */
function MonthCalendar({ sessions, goal }: { sessions: SessionSummary[]; goal: number }) {
  const now = new Date();
  const byDay = totalsByDay(sessions);
  const todayKey = dayKey(now);
  const cells = monthGrid(now.getFullYear(), now.getMonth());
  return (
    <Card testID="progress-calendar">
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', marginBottom: space.md }}>
        <Text style={font.h3}>{now.toLocaleDateString(undefined, { month: 'long' })}</Text>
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
    </Card>
  );
}

function RecordTile({ label, value, sub, accent, testID }: { label: string; value: string; sub?: string; accent?: boolean; testID?: string }) {
  return (
    <Card style={styles.tile} testID={testID}>
      <Text style={font.small}>{label}</Text>
      <Text style={[styles.tileValue, accent && { color: colors.accent }]} numberOfLines={1} adjustsFontSizeToFit>
        {value}
      </Text>
      {sub ? <Text style={font.tiny}>{sub}</Text> : null}
    </Card>
  );
}

export default function Trends() {
  const [data, setData] = useState<TrendsResponse | null>(null);
  const [summary, setSummary] = useState<MeSummary | null>(null);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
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

  const totals = data?.totals ?? summary;
  // API returns points in any order; show oldest → newest.
  const points = [...(data?.points ?? [])].sort((a, b) => a.date.localeCompare(b.date));
  const judged = sessions.filter((s) => s.stats && s.stats.made + s.stats.missed >= 5);
  const best = judged.reduce<SessionSummary | null>((m, s) => ((s.stats?.make_pct ?? -1) > (m?.stats?.make_pct ?? -1) ? s : m), null);
  const mostShots = sessions.reduce((m, s) => Math.max(m, s.stats?.attempts ?? 0), 0);
  const totalMade = sessions.reduce((m, s) => m + (s.stats?.made ?? 0), 0);
  const totalShots = sessions.reduce((m, s) => m + (s.stats?.attempts ?? 0), 0);
  const shortDate = (iso: string) => new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
  const first = points.find((p) => p.make_pct != null)?.make_pct;
  const last = [...points].reverse().find((p) => p.make_pct != null)?.make_pct;
  const delta = first != null && last != null && points.length > 1 ? Math.round(last - first) : null;

  return (
    <Screen
      testID="screen-trends"
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} tintColor={colors.accent} />}
    >
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: space.lg }}>
        <Text style={font.h1}>Progress</Text>
        {totals ? <Text style={font.small} testID="trends-totals">{totals.attempts} shots logged</Text> : null}
      </View>
      <ErrorBanner message={error} />
      {loading ? <Loading /> : null}

      <MonthCalendar sessions={sessions} goal={goal} />

      {locked ? (
        <View style={{ marginTop: space.lg }}>
          <LockedCard title="Make % over time" description="See your make % session by session and spot what's improving." testID="trends-locked" />
        </View>
      ) : null}

      {data ? (
        <Card testID="trends-chart" style={{ marginTop: space.lg }}>
          <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: space.sm }}>
            <Text style={font.h3}>Make rate by session</Text>
            {last != null ? (
              <Text style={styles.big}>
                {fmtPct(last)}
                {delta != null ? <Text style={{ fontSize: 15 }}>{`  ${delta >= 0 ? '+' : ''}${delta}`}</Text> : null}
              </Text>
            ) : null}
          </View>
          <LineChart values={points.map((p) => p.make_pct)} testID="trends-line" />
          <Text style={[font.tiny, { marginTop: space.sm }]}>Counts judged shots only. Uncertain shots are left out until you call them.</Text>
        </Card>
      ) : null}

      {sessions.length ? (
        <>
          <SectionTitle>Personal records</SectionTitle>
          <View testID="progress-records" style={styles.tiles}>
            <RecordTile label="Best session" value={best ? fmtPct(best.stats?.make_pct) : '–'} sub={best ? `${best.stats?.made}/${(best.stats?.made ?? 0) + (best.stats?.missed ?? 0)} · ${shortDate(best.created_at)}` : 'Needs 5 judged shots'} accent />
            <RecordTile label="Most shots" value={mostShots ? String(mostShots) : '–'} sub="in one session" />
            <RecordTile label="Current streak" value={`${summary?.streak_days ?? 0} ${(summary?.streak_days ?? 0) === 1 ? 'day' : 'days'}`} sub={`Goal: ${goal} shots a day`} />
            <RecordTile label="Total makes" value={totalMade.toLocaleString()} sub={`${totalShots.toLocaleString()} shots taken`} testID="progress-total-makes" />
          </View>
        </>
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  grid: { flexDirection: 'row', flexWrap: 'wrap' },
  cell: { width: `${100 / 7}%`, padding: 2.5, alignItems: 'stretch' },
  dow: { textAlign: 'center', fontSize: 11, fontWeight: '700', color: colors.textMuted, paddingBottom: 6 },
  dayBox: { height: 34, borderRadius: 9, alignItems: 'center', justifyContent: 'center' },
  today: { borderWidth: 2, borderStyle: 'dashed', borderColor: colors.accent },
  dayNum: { fontSize: 12, fontWeight: '700' },
  big: { fontFamily: display.heavy, fontSize: 26, lineHeight: 28, color: colors.accent },
  tiles: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  tile: { flexBasis: '48%', flexGrow: 1, padding: space.md, gap: 2 },
  tileValue: { fontFamily: display.heavy, fontSize: 30, lineHeight: 32, color: colors.text },
});
