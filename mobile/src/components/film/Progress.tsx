import React, { useState } from 'react';
import { ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import type { Kind } from '../../film/model';
import { progress, shotsCsv, usedKinds } from '../../film/progress';
import type { Film } from '../../film/store';
import { judgedLine } from '../../lib/recap';
import { shareResults } from '../../lib/shareResults';
import { colors, display, font, space, tnum } from '../../theme';
import { LineChart } from '../LineChart';
import { Segmented } from '../Segmented';
import { Button, ErrorBanner } from '../ui';
import { IconButton } from './parts';

/** Every session on this phone together: the make rate over time, by shot type, and the best ones. */
export function Progress({ films, onClose }: { films: Film[]; onClose: () => void }) {
  const win = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const [kind, setKind] = useState<Kind | null>(null);
  const [error, setError] = useState<string | null>(null);
  const kinds = usedKinds(films);
  const p = progress(films, kind);
  const width = Math.min(win.width - insets.left - insets.right, 520);
  const rows: Array<[string, number]> = [
    ['Sessions', p.sessions],
    ['Most makes in a session', p.mostMakes],
    ['Best run of makes', p.bestRun],
  ];

  const save = async () => {
    setError(null);
    try {
      await shareResults(`airball-shots-${new Date().toISOString().slice(0, 10)}.csv`, shotsCsv(films), true);
    } catch {
      setError('The spreadsheet could not be made. Free up some space and try again.');
    }
  };

  return (
    <ScrollView testID="screen-film-progress" style={{ flex: 1, backgroundColor: colors.bg }} contentContainerStyle={{ alignItems: 'center', paddingTop: insets.top + 8, paddingBottom: insets.bottom + space.xl }}>
      <View style={{ width, paddingHorizontal: 20 }}>
        <View style={styles.head}>
          <IconButton testID="progress-close" icon="chevron-back" label="Go back" onPress={onClose} />
          <Text style={font.title} accessibilityRole="header">Progress</Text>
        </View>
        {kinds.length ? <Segmented testID="progress-kind" label="Show one shot type" options={kinds} value={kind} onChange={setKind} /> : null}
        {p.called ? (
          <>
            <Text style={[font.d2, { fontSize: 56, lineHeight: 58 }]} maxFontSizeMultiplier={1.2} testID="progress-pct">{Math.round((100 * p.made) / p.called)}%</Text>
            <Text style={[font.body, { marginBottom: space.lg }]} testID="progress-tally">{judgedLine(p.made, p.called)}</Text>
            <LineChart key={kind ?? 'all'} points={p.days} testID="progress-chart" />
            <View style={{ marginTop: space.lg }}>
              {rows.map(([label, value]) => (
                <View key={label} style={styles.row}>
                  <Text style={[font.body, { flex: 1 }]}>{label}</Text>
                  <Text style={styles.value} maxFontSizeMultiplier={1.3}>{value}</Text>
                </View>
              ))}
            </View>
          </>
        ) : (
          <Text style={font.body} testID="progress-empty">Call the shots in one of your videos and your make rate starts here.</Text>
        )}
        {films.some((f) => f.marks.length) ? (
          <View style={{ marginTop: space.lg }}>
            <ErrorBanner message={error} testID="progress-error" />
            <Button testID="progress-export" title="Export every shot as a spreadsheet" variant="secondary" onPress={() => void save()} />
          </View>
        ) : null}
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  head: { flexDirection: 'row', alignItems: 'center', minHeight: 56, marginLeft: -14, marginBottom: space.sm },
  row: { flexDirection: 'row', alignItems: 'center', minHeight: 52, borderTopWidth: 1, borderColor: colors.border },
  value: { fontFamily: display.num, fontSize: 26, lineHeight: 30, color: colors.text, ...tnum },
});
