import React, { useCallback, useState } from 'react';
import { RefreshControl, Text, View } from 'react-native';
import { ApiError, api } from '../../src/api/client';
import type { MeSummary, TrendsResponse } from '../../src/api/types';
import { BarChart } from '../../src/components/BarChart';
import { Card, ErrorBanner, Loading, LockedCard, Screen, SectionTitle, Stat } from '../../src/components/ui';
import { fmtPct } from '../../src/lib/format';
import { useOnFocus } from '../../src/lib/useOnFocus';
import { colors, font, space } from '../../src/theme';

export default function Trends() {
  const [data, setData] = useState<TrendsResponse | null>(null);
  const [summary, setSummary] = useState<MeSummary | null>(null);
  const [locked, setLocked] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    try {
      const sum = await api.summary().catch(() => null);
      setSummary(sum);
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
  const bars = points.map((p) => {
    const d = new Date(p.date);
    return {
      key: p.session_id,
      label: isNaN(d.getTime()) ? '' : `${d.getMonth() + 1}/${d.getDate()}`,
      value: p.make_pct,
    };
  });
  const best = points.reduce<number | null>((m, p) => (p.make_pct != null && (m == null || p.make_pct > m) ? p.make_pct : m), null);

  return (
    <Screen
      testID="screen-trends"
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} tintColor={colors.accent} />}
    >
      <Text style={font.h1}>Trends</Text>
      <Text style={[font.small, { marginTop: space.xs, marginBottom: space.lg }]}>How your shooting is moving over time.</Text>
      <ErrorBanner message={error} />
      {loading ? <Loading /> : null}

      {totals ? (
        <Card testID="trends-totals">
          <View style={{ flexDirection: 'row' }}>
            <Stat label="Sessions" value={String(totals.sessions)} />
            <Stat label="Attempts" value={String(totals.attempts)} />
            <Stat label="Made" value={String(totals.made)} color={colors.made} />
            <Stat label="Make %" value={fmtPct(totals.make_pct)} color={colors.accent} />
          </View>
        </Card>
      ) : null}

      {locked ? (
        <View style={{ marginTop: space.lg }}>
          <LockedCard title="Session trends" description="See your make % session by session and spot what's improving." testID="trends-locked" />
        </View>
      ) : null}

      {data ? (
        <>
          <SectionTitle right={best != null ? <Text style={font.small}>Best {fmtPct(best)}</Text> : null}>Make % by session</SectionTitle>
          <Card testID="trends-chart">
            {bars.length ? (
              <BarChart bars={bars} testID="trends-bars" />
            ) : (
              <Text style={font.small}>Finish a session to see your first bar.</Text>
            )}
          </Card>
          {points.length ? (
            <>
              <SectionTitle>Sessions</SectionTitle>
              <Card>
                {[...points].reverse().map((p) => (
                  <View key={p.session_id} style={{ flexDirection: 'row', justifyContent: 'space-between', paddingVertical: 8, borderBottomWidth: 1, borderBottomColor: colors.border }}>
                    <Text style={font.body}>{new Date(p.date).toLocaleDateString()}</Text>
                    <Text style={font.small}>{p.made}/{p.made + p.missed} · {p.attempts} att</Text>
                    <Text style={[font.body, { color: colors.accent, fontWeight: '700', width: 48, textAlign: 'right' }]}>{fmtPct(p.make_pct)}</Text>
                  </View>
                ))}
              </Card>
            </>
          ) : null}
          <Text style={[font.tiny, { marginTop: space.md }]}>Make % counts judged shots only (uncertain shots are left out). Beta estimates.</Text>
        </>
      ) : null}
    </Screen>
  );
}
