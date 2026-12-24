import { router } from 'expo-router';
import React from 'react';
import { Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { type Call, isChanged, tally, tallyLine, whoCalled } from '../../film/model';
import type { Film } from '../../film/store';
import { fmtDate, fmtDuration } from '../../lib/format';
import { bestRun, halves } from '../../lib/recap';
import { colors, display, font, space, text, tnum } from '../../theme';
import { Actions, type DockAction } from '../Actions';
import { useCountUp } from '../score/motion';
import { MarkLegend, ShotMark, ShotStrip } from '../score/ShotMarks';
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
  const pct = called ? `${Math.round((made / called) * 100)}%` : null;
  const shown = useCountUp(made, { duration: 900 });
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
          <View style={styles.hero} accessible accessibilityLabel={`${tallyLine(marks)}, ${pct}`}>
            <Text style={font.hero} maxFontSizeMultiplier={1}>{shown}</Text>
            <View style={{ flex: 1, paddingBottom: 6 }}>
              <Text style={font.h2} testID="film-recap-tally">{tallyLine(marks)}</Text>
              <Text style={[font.d3, { color: colors.accent }]} testID="film-recap-pct">{pct}</Text>
            </View>
          </View>
        ) : (
          <>
            <Text style={[font.d2, { marginTop: space.md }]}>No calls yet</Text>
            <Text style={font.h2} testID="film-recap-tally">{tallyLine(marks)}</Text>
          </>
        )}
        {who ? <Text style={[font.body, { color: colors.textMuted, marginTop: 4 }]} testID="film-recap-who">{who}</Text> : null}
        {marks.length ? (
          <View style={{ marginTop: space.lg, gap: 10 }}>
            <ShotStrip marks={marks.map((m) => m.call ?? 'open')} size={12} gap={5} />
            <MarkLegend open="No call yet" />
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
          <Actions primary={primary} secondary={secondary} />
        </View>
        <View style={styles.grid}>
          {marks.map((m, i) => (
            <Pressable
              key={m.id}
              testID={`recap-shot-${i + 1}`}
              accessibilityRole="button"
              accessibilityLabel={`Shot ${i + 1}, ${m.call ? WORD[m.call][0] : 'no call yet'}${isChanged(m) ? ', changed by you' : ''}`}
              onPress={() => router.navigate(`/film/${film.id}?close=1&shot=${m.id}`)}
              style={({ pressed }) => [styles.cell, { width: cell }, pressed && { backgroundColor: colors.surfaceAlt }]}
            >
              <Text style={styles.cellNum} allowFontScaling={false}>{i + 1}</Text>
              <ShotMark mark={m.call ?? 'open'} size={14} />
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
  head: { flexDirection: 'row', alignItems: 'center', marginRight: -12, minHeight: 56, zIndex: 1 },
  when: { flex: 1, fontFamily: text.semibold, fontSize: 16, color: colors.text },
  hero: { flexDirection: 'row', alignItems: 'flex-end', gap: 14, marginTop: space.md },
  facts: { flexDirection: 'row', flexWrap: 'wrap', columnGap: space.md, rowGap: space.md, marginTop: space.lg, paddingTop: space.md, borderTopWidth: 1, borderColor: colors.border },
  fact: { fontFamily: display.num, fontSize: 26, lineHeight: 30, color: colors.text, ...tnum },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: GAP, marginTop: space.lg },
  cell: { height: 48, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingLeft: 9, paddingRight: 8, backgroundColor: colors.surface, borderRadius: 10 },
  cellNum: { fontFamily: display.num, fontSize: 20, lineHeight: 24, color: colors.text, ...tnum },
});
