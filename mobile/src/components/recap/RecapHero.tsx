import React from 'react';
import { StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import type { FinalOutcome, SessionStats, Shot } from '../../api/types';
import { fmtPct } from '../../lib/format';
import { halves, judgedLine } from '../../lib/recap';
import { sessionStats } from '../../lib/stats';
import { colors, display, font, space } from '../../theme';
import { Bounce } from '../Bounce';
import { ActionDock, type DockAction } from '../court/ActionDock';
import { SeamPatch } from './SeamPatch';

/** The workout in order, one mark per attempt: tall for a make, short for a miss, hollow while pending. */
function ShotTape({ shots }: { shots: Shot[] }) {
  const real = shots.filter((s) => s.final_outcome !== 'not_a_shot');
  const mark: Partial<Record<FinalOutcome, object>> = {
    made: { height: 44, backgroundColor: colors.made },
    missed: { height: 16, backgroundColor: colors.missed },
    uncertain: { height: 28, borderWidth: 1.5, borderColor: colors.uncertain },
  };
  return (
    <View accessible accessibilityLabel="Your shots in the order you took them" testID="recap-tape">
      {/* Long workouts have no room for gaps: the marks need the width. */}
      <View style={[styles.tape, real.length > 50 && { gap: real.length > 90 ? 0 : 1 }]}>
        {real.map((s) => (
          <View key={s.shot_id} style={[styles.tick, mark[s.final_outcome]]} />
        ))}
      </View>
      <View style={styles.keyRow}>
        {([['Make', styles.keyMake], ['Miss', styles.keyMiss], ['No call', styles.keyOpen]] as const).map(([t, st]) => (
          <View key={t} style={styles.key}>
            <View style={[{ width: 6 }, st]} />
            <Text style={font.small}>{t}</Text>
          </View>
        ))}
      </View>
    </View>
  );
}

/** The top of a session: judged percentage with its denominator, what is still open, one next step. */
export function RecapHero({
  shots,
  stats,
  origin,
  celebrate,
  primary,
  secondary,
}: {
  shots: Shot[];
  /** The server's totals, which also count shots the player reported. */
  stats?: SessionStats | null;
  /** Who made the calls, in words. */
  origin: string;
  celebrate: boolean;
  primary: DockAction;
  secondary?: DockAction;
}) {
  const win = useWindowDimensions();
  const s = Math.min(win.width, 520) / 390;
  const st = sessionStats(shots, stats ?? null);
  const had = shots.filter((x) => x.outcome === 'uncertain').length;
  const h = halves(shots);
  const half = (x: { made: number; judged: number }) => `${x.made} of ${x.judged}`;
  const pct = fmtPct(st.make_pct);
  const size = (pct.length > 3 ? 170 : 218) * s;
  return (
    <View>
      {st.judged ? (
        <Text testID="recap-pct" allowFontScaling={false} style={[styles.pct, { fontSize: size, lineHeight: size * 1.2, marginTop: -size * 0.19, marginLeft: -space.lg - size * 0.03, letterSpacing: -size * 0.02, marginBottom: -size * 0.12 }]}>
          {pct}
        </Text>
      ) : (
        <Text testID="recap-pct" style={[font.h1, { fontSize: 54, lineHeight: 56, marginBottom: space.md }]}>No calls yet</Text>
      )}
      <Text style={styles.line} testID="recap-judged">{judgedLine(st.made, st.judged)}</Text>
      <Text style={[font.body, { color: colors.textMuted, marginTop: 4 }]} testID="recap-pending">
        {st.pending ? `${st.pending} still pending. ` : 'Nothing pending. '}
        {st.attempts} {st.attempts === 1 ? 'attempt' : 'attempts'}.
      </Text>

      {celebrate && had > 0 ? (
        <View style={styles.party} testID="recap-celebrate">
          <SeamPatch stitches={had} sewn={had - st.pending} size={128} />
          <View style={{ flex: 1 }}>
            <Text style={font.h2}>Film's done</Text>
            <Text style={[font.small, { marginTop: 2 }]}>You closed the seam on this session's patch.</Text>
          </View>
          <Bounce pose="cheer" size={84} />
        </View>
      ) : null}

      <View style={{ marginTop: space.lg }}>
        <ActionDock primary={primary} secondary={secondary} />
      </View>

      {shots.length ? (
        <View style={{ marginTop: space.xl }}>
          <ShotTape shots={shots} />
          {h ? (
            <View style={styles.halves} testID="recap-halves">
              {(['First half', 'Second half'] as const).map((t, i) => (
                <View key={t} style={{ flex: 1 }}>
                  <Text style={styles.halfNum}>{half(h[i])}</Text>
                  <Text style={font.small}>{t}, judged shots</Text>
                </View>
              ))}
            </View>
          ) : null}
        </View>
      ) : null}
      <Text style={[font.small, { marginTop: space.lg }]} testID="recap-origin">{origin}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  pct: { fontFamily: display.paint, color: colors.accent, includeFontPadding: false },
  line: { color: colors.text, fontSize: 20, fontWeight: '700' },
  party: { flexDirection: 'row', alignItems: 'center', gap: space.md, marginTop: space.lg },
  tape: { flexDirection: 'row', alignItems: 'flex-end', gap: 3, height: 44, flexWrap: 'nowrap' },
  tick: { flex: 1, maxWidth: 14, borderRadius: 1 },
  keyRow: { flexDirection: 'row', gap: space.lg, marginTop: space.sm },
  key: { flexDirection: 'row', alignItems: 'flex-end', gap: 6 },
  keyMake: { height: 16, marginBottom: 2, backgroundColor: colors.made },
  keyMiss: { height: 7, marginBottom: 2, backgroundColor: colors.missed },
  keyOpen: { height: 12, marginBottom: 2, borderWidth: 1.5, borderColor: colors.uncertain },
  halves: { flexDirection: 'row', gap: space.lg, marginTop: space.lg },
  halfNum: { fontFamily: display.heavy, fontSize: 34, lineHeight: 38, color: colors.text },
});
