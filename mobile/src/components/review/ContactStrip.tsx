import React, { useEffect, useRef } from 'react';
import { ImageSourcePropType, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import type { CorrectionLabel } from '../../api/types';
import { colors } from '../../theme';
import { ShotMark, type Mark } from '../score/ShotMarks';

export interface Frame {
  id: number;
  thumb: ImageSourcePropType | null;
  call: CorrectionLabel | null;
}

const SEG = 36;
const GAP = 4;
const MARK: Record<CorrectionLabel, { mark: Mark | null; word: string }> = {
  made: { mark: 'made', word: 'made' },
  missed: { mark: 'missed', word: 'missed' },
  not_a_shot: { mark: null, word: 'not a shot' },
  cant_tell: { mark: 'open', word: "can't tell" },
};

/** The shots in this review as a row of segments: called ones carry their mark, the one on screen is lit. */
export function ContactStrip({ frames, index, onSelect, disabled }: { frames: Frame[]; index: number; onSelect: (i: number) => void; disabled: boolean }) {
  const ref = useRef<React.ComponentRef<typeof ScrollView>>(null);
  useEffect(() => {
    ref.current?.scrollTo({ x: Math.max(0, (index - 3) * (SEG + GAP)), animated: false });
  }, [index]);
  return (
    <ScrollView ref={ref} horizontal showsHorizontalScrollIndicator={false} style={{ flexGrow: 0 }} contentContainerStyle={{ gap: GAP, flexGrow: 1 }} testID="review-strip">
      {frames.map((f, i) => {
        const on = i === index;
        const m = f.call ? MARK[f.call] : null;
        return (
          <Pressable
            key={f.id}
            testID={`review-frame-${f.id}`}
            accessibilityRole="button"
            accessibilityState={{ selected: on }}
            accessibilityLabel={`Shot ${f.id}${m ? `, ${m.word}` : ', no call yet'}`}
            disabled={disabled}
            onPress={() => onSelect(i)}
            style={{ flex: 1, minWidth: SEG, height: 48, justifyContent: 'center' }}
          >
            <View style={[styles.seg, f.call && styles.done, on && styles.on]}>{m?.mark && !on ? <ShotMark mark={m.mark} size={10} /> : null}</View>
          </Pressable>
        );
      })}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  seg: { height: 18, borderRadius: 5, backgroundColor: colors.surfaceAlt, alignItems: 'center', justifyContent: 'center' },
  done: { backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border },
  on: { backgroundColor: colors.text, borderColor: colors.text },
});
