import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { dayKey, weekOf } from '../../lib/activity';
import type { DayState } from '../../lib/streak';
import { colors, font, text } from '../../theme';

const STATE_WORD: Record<DayState | 'future', string> = {
  goal: 'ring closed',
  shot: 'streak kept',
  rest: 'rest day',
  none: 'no session',
  open: 'not kept yet',
  future: '',
};

/**
 * One day. Filled volt: ring closed. Outline: shot (streak kept). Dashed outline: rest day. Plain number: nothing.
 * Today carries a second ring.
 */
export function DayCircle({ date, state, today, size = 40 }: { date: Date; state: DayState | 'future'; today?: boolean; size?: number }) {
  const goal = state === 'goal';
  return (
    <View style={{ width: size + 10, height: size + 10, alignItems: 'center', justifyContent: 'center' }}>
      {today ? <View style={[styles.todayRing, { width: size + 10, height: size + 10, borderRadius: (size + 10) / 2 }]} /> : null}
      <View
        style={[
          { width: size, height: size, borderRadius: size / 2, alignItems: 'center', justifyContent: 'center' },
          goal && { backgroundColor: colors.accent },
          state === 'shot' && { borderWidth: 1.5, borderColor: colors.outline },
          state === 'rest' && { borderWidth: 1.5, borderColor: colors.outline, borderStyle: 'dashed' },
        ]}
      >
        <Text
          maxFontSizeMultiplier={1.2}
          style={[
            styles.num,
            { fontSize: size >= 40 ? 15 : 14 },
            goal && { color: colors.onAccent },
            (state === 'none' || state === 'future') && { color: colors.textFaint, fontFamily: text.medium },
            state === 'rest' && { color: colors.textMuted },
          ]}
        >
          {date.getDate()}
        </Text>
      </View>
    </View>
  );
}

export function dayLabel(date: Date, state: DayState | 'future'): string {
  const word = STATE_WORD[state];
  return `${date.toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' })}${word ? `, ${word}` : ''}`;
}

const DOW = ['S', 'M', 'T', 'W', 'T', 'F', 'S'];

/** The last seven days, today last. */
export function WeekStrip({ states, now = new Date(), testID }: { states: Map<string, DayState>; now?: Date; testID?: string }) {
  const days = Array.from({ length: 7 }, (_, i) => new Date(now.getFullYear(), now.getMonth(), now.getDate() - 6 + i));
  return (
    <View style={styles.week} testID={testID}>
      {days.map((d, i) => {
        const k = dayKey(d);
        const st = states.get(k) ?? (i === 6 ? 'open' : 'none');
        return (
          <View key={k} style={styles.wd} accessible accessibilityLabel={dayLabel(d, st)}>
            <Text style={font.tiny} maxFontSizeMultiplier={1.2}>{DOW[d.getDay()]}</Text>
            <DayCircle date={d} state={st} today={i === 6} />
          </View>
        );
      })}
    </View>
  );
}

/** Days shot this calendar week (Monday first), for the "x of 7 days" count. */
export function daysThisWeek(states: Map<string, DayState>, now = new Date()): number {
  return weekOf(now).filter((d) => {
    const s = states.get(dayKey(d));
    return s === 'goal' || s === 'shot';
  }).length;
}

const styles = StyleSheet.create({
  week: { flexDirection: 'row', justifyContent: 'space-between' },
  wd: { alignItems: 'center', gap: 2, minWidth: 44 },
  num: { fontFamily: text.semibold, color: colors.text },
  todayRing: { position: 'absolute', borderWidth: 2, borderColor: colors.text },
});
