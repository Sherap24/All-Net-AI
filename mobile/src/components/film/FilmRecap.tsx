import { Ionicons } from '@expo/vector-icons';
import { router } from 'expo-router';
import React from 'react';
import { Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { type Call, isChanged, tally, tallyLine, whoCalled } from '../../film/model';
import type { Film } from '../../film/store';
import { fmtDate, fmtDuration } from '../../lib/format';
import { bestRun, halves } from '../../lib/recap';
import { colors, display, font, space } from '../../theme';
import { ActionDock, type DockAction } from '../court/ActionDock';
import { PaintNumber } from '../PaintNumber';
import { Tape } from '../recap/Tape';
import { ChangedMark, IconButton, TextButton } from './parts';

const WORD = { made: ['make', 'makes'], missed: ['miss', 'misses'] } as const;
const COLUMNS = 6;
const GAP = 3;

/** How a filmed session went, who made the calls, and the way back into every shot. */
export function FilmRecap({ film, onClose, onDelete }: { film: Film; onClose: () => void; onDelete: () => void }) {
  const win = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const { marks } = film;
  const { made, called, waiting } = tally(marks);
  const who = whoCalled(film);
  const width = Math.min(win.width - insets.left - insets.right, 520);
  const s = width / 390;
  const pct = called ? `${Math.round((made / called) * 100)}%` : null;
  const size = (pct && pct.length > 3 ? 168 : 206) * s;
  const parts = halves(marks.map((m) => ({ final_outcome: m.call ?? 'uncertain' })));

  /** Every make, or every miss, slow and close, one after another. */
  const watch = (c: Call): DockAction | null => {
    const list = marks.filter((m) => m.call === c);
    if (!list.length) return null;
    return { testID: `recap-watch-${c}`, title: `Watch the ${list.length === 1 ? '' : `${list.length} `}${WORD[c][list.length === 1 ? 0 : 1]}`, onPress: () => router.navigate(`/film/${film.id}?close=1&shot=${list[0].id}&only=${c}`) };
  };
  const rest: DockAction | null = waiting ? { testID: 'recap-call', title: `Call ${waiting} ${waiting === 1 ? 'shot' : 'shots'}`, onPress: () => router.navigate(`/film/${film.id}?close=1&review=1`) } : null;
  const whole: DockAction = { testID: 'recap-whole', title: 'Watch the whole video', onPress: () => router.navigate(`/film/${film.id}`) };
  const actions = [rest, watch('missed'), watch('made')].filter((a): a is DockAction => a !== null);
  const [primary, secondary] = actions.length ? actions : [whole];
  const facts = [...(parts ? [[`${parts[0].made} of ${parts[0].judged}`, 'First half'], [`${parts[1].made} of ${parts[1].judged}`, 'Second half']] : []), ...(called ? [[String(bestRun(marks.map((m) => m.call))), 'Best run of makes']] : [])];
  const cell = Math.floor((width - 40 - GAP * (COLUMNS - 1)) / COLUMNS);

  return (
    <ScrollView testID="screen-film-recap" style={{ flex: 1, backgroundColor: colors.bg }} contentContainerStyle={{ alignItems: 'center', paddingTop: insets.top, paddingBottom: insets.bottom + space.xl }}>
      <View style={{ width, paddingHorizontal: 20 }}>
        <View style={styles.head}>
          <Text style={styles.when} testID="recap-when">{fmtDate(film.createdAt)}, {fmtDuration(film.durationS)}</Text>
          <IconButton testID="recap-delete" icon="trash-outline" label="Delete this video" onPress={onDelete} />
          <IconButton testID="recap-close" icon="close" label="Back to your videos" onPress={onClose} />
        </View>
        {pct ? (
          <PaintNumber testID="film-recap-pct" style={{ color: colors.accent, fontSize: size, lineHeight: size * 1.2, marginTop: -size * 0.17, marginBottom: -size * 0.14, marginLeft: -20 + 14 * s - size * 0.035, letterSpacing: -size * 0.02 }}>{pct}</PaintNumber>
        ) : (
          <Text style={[font.h1, { fontSize: 54, lineHeight: 56, marginBottom: space.md }]}>No calls yet</Text>
        )}
        <Text style={styles.line} testID="film-recap-tally">{tallyLine(marks)}</Text>
        {who ? <Text style={[font.body, { color: colors.textMuted, marginTop: 4 }]} testID="film-recap-who">{who}</Text> : null}
        {marks.length ? (
          <View style={{ marginTop: space.lg }} accessible accessibilityLabel="Your shots in the order you took them">
            <Tape marks={marks.map((m) => m.call ?? 'open')} height={46} />
          </View>
        ) : null}
        {facts.length ? (
          <View style={styles.facts}>
            {facts.map(([value, label]) => (
              <View key={label} style={{ flexGrow: 1, flexBasis: 90 }}>
                <Text style={styles.fact} maxFontSizeMultiplier={1.3}>{value}</Text>
                <Text style={font.small}>{label}</Text>
              </View>
            ))}
          </View>
        ) : null}
        <View style={{ marginTop: space.xl }}>
          <ActionDock primary={primary} secondary={secondary} />
        </View>
        <View style={styles.grid}>
          {marks.map((m, i) => (
            <Pressable
              key={m.id}
              testID={`recap-shot-${i + 1}`}
              accessibilityRole="button"
              accessibilityLabel={`Shot ${i + 1}, ${m.call ? WORD[m.call][0] : 'no call yet'}${isChanged(m) ? ', changed by you' : ''}`}
              onPress={() => router.navigate(`/film/${film.id}?close=1&shot=${m.id}`)}
              style={({ pressed }) => [styles.cell, { width: cell }, pressed && { backgroundColor: colors.border }]}
            >
              <Text style={styles.cellNum} allowFontScaling={false}>{i + 1}</Text>
              {m.call ? <Ionicons name={m.call === 'made' ? 'checkmark' : 'close'} size={18} color={m.call === 'made' ? colors.made : colors.missed} /> : <View style={styles.dash} />}
              {isChanged(m) ? <ChangedMark /> : null}
            </Pressable>
          ))}
        </View>
        {primary === whole ? null : (
          <View style={{ alignItems: 'flex-start', marginLeft: -8, marginTop: space.sm }}>
            <TextButton testID="recap-whole" title={whole.title} onPress={whole.onPress} />
          </View>
        )}
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  /** Above the number, whose tall line box would otherwise take the taps. */
  head: { flexDirection: 'row', alignItems: 'center', marginRight: -12, minHeight: 52, zIndex: 1 },
  when: { flex: 1, fontSize: 16, fontWeight: '700', color: colors.text },
  line: { fontSize: 20, fontWeight: '700', color: colors.text },
  facts: { flexDirection: 'row', flexWrap: 'wrap', columnGap: space.md, rowGap: space.md, marginTop: space.lg },
  fact: { fontFamily: display.heavy, fontSize: 30, lineHeight: 34, color: colors.text, textTransform: 'uppercase' },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: GAP, marginTop: space.lg },
  cell: { height: 48, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingLeft: 9, paddingRight: 6, backgroundColor: colors.surface },
  cellNum: { fontFamily: display.heavy, fontSize: 22, lineHeight: 26, color: colors.text },
  dash: { width: 12, height: 3, marginRight: 3, backgroundColor: colors.uncertain },
});
