import { Ionicons } from '@expo/vector-icons';
import React, { useEffect, useRef } from 'react';
import { Image, ImageSourcePropType, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import type { CorrectionLabel } from '../../api/types';
import { colors, display } from '../../theme';

export interface Frame {
  id: number;
  thumb: ImageSourcePropType | null;
  call: CorrectionLabel | null;
}

const FRAME = 52;
const GAP = 3;
const MARK: Record<CorrectionLabel, { icon: React.ComponentProps<typeof Ionicons>['name']; color: string; word: string }> = {
  made: { icon: 'checkmark', color: colors.made, word: 'made' },
  missed: { icon: 'close', color: colors.missed, word: 'missed' },
  not_a_shot: { icon: 'remove', color: colors.uncertain, word: 'not a shot' },
  cant_tell: { icon: 'help', color: colors.uncertain, word: "can't tell" },
};

const Holes = () => (
  <View style={styles.holes}>
    {[0, 1, 2, 3, 4].map((n) => (
      <View key={n} style={styles.hole} />
    ))}
  </View>
);

/** The shots in this review as a strip of film. The one on screen is lit; finished ones carry their call. */
export function ContactStrip({ frames, index, onSelect, disabled }: { frames: Frame[]; index: number; onSelect: (i: number) => void; disabled: boolean }) {
  const ref = useRef<React.ComponentRef<typeof ScrollView>>(null);
  useEffect(() => {
    ref.current?.scrollTo({ x: Math.max(0, (index - 2) * (FRAME + GAP)), animated: false });
  }, [index]);
  return (
    <ScrollView ref={ref} horizontal showsHorizontalScrollIndicator={false} style={styles.strip} contentContainerStyle={{ paddingHorizontal: 20 }} testID="review-strip">
      {frames.map((f, i) => {
        const on = i === index;
        const mark = f.call ? MARK[f.call] : null;
        return (
          <Pressable
            key={f.id}
            testID={`review-frame-${f.id}`}
            accessibilityRole="button"
            accessibilityState={{ selected: on }}
            accessibilityLabel={`Shot ${f.id}${mark ? `, ${mark.word}` : ', no call yet'}`}
            disabled={disabled}
            onPress={() => onSelect(i)}
            style={{ width: FRAME, marginRight: GAP }}
          >
            <Holes />
            <View style={[styles.frame, on && styles.on]}>
              {f.thumb ? <Image source={f.thumb} style={[StyleSheet.absoluteFill, { width: '100%', height: '100%' }, !on && { opacity: mark ? 0.3 : 0.85 }]} resizeMode="cover" /> : null}
              {mark ? <Ionicons name={mark.icon} size={24} color={mark.color} /> : <Text allowFontScaling={false} style={styles.num}>{f.id}</Text>}
            </View>
            <Holes />
          </Pressable>
        );
      })}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  strip: { flexGrow: 0, backgroundColor: colors.film },
  holes: { flexDirection: 'row', justifyContent: 'space-around', paddingVertical: 3 },
  hole: { width: 5, height: 4, borderRadius: 1, backgroundColor: colors.border },
  frame: { height: 46, backgroundColor: colors.surface, alignItems: 'center', justifyContent: 'center', overflow: 'hidden' },
  on: { borderWidth: 3, borderColor: colors.accent },
  num: { position: 'absolute', left: 4, bottom: 0, fontFamily: display.bold, fontSize: 17, lineHeight: 20, color: colors.text, textShadowColor: '#000', textShadowRadius: 4 },
});
