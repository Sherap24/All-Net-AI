import { Ionicons } from '@expo/vector-icons';
import React from 'react';
import { Image, Pressable, StyleSheet, Text, View } from 'react-native';
import { resolveMediaUrl } from '../api/config';
import type { Shot } from '../api/types';
import { fmtConfidence, fmtTime } from '../lib/format';
import { colors, font, radius, space } from '../theme';
import { OutcomeChip } from './chips';
import { Chip } from './ui';

export function ShotRow({ shot, onPress }: { shot: Shot; onPress: () => void }) {
  const thumb = resolveMediaUrl(shot.thumbnail_url);
  return (
    <Pressable
      testID={`shot-row-${shot.shot_id}`}
      accessibilityRole="button"
      accessibilityLabel={`Review shot ${shot.shot_id} at ${fmtTime(shot.release_time_s)}, ${shot.final_outcome}`}
      onPress={onPress}
      style={({ pressed }) => [styles.row, pressed && { opacity: 0.85 }]}
    >
      <View style={styles.thumb}>
        {thumb ? (
          <Image source={{ uri: thumb }} style={StyleSheet.absoluteFill} resizeMode="cover" />
        ) : (
          <Ionicons name="basketball-outline" size={22} color={colors.textFaint} />
        )}
      </View>
      <View style={{ flex: 1 }}>
        <View style={styles.top}>
          <Text style={font.h3}>#{shot.shot_id}</Text>
          <Text style={font.small}>{fmtTime(shot.release_time_s)}</Text>
          <OutcomeChip outcome={shot.final_outcome} testID={`shot-outcome-${shot.shot_id}`} />
          {shot.correction ? (
            <Chip text="You corrected this" color={colors.text} bg={colors.surfaceAlt} icon="create-outline" testID={`shot-corrected-${shot.shot_id}`} />
          ) : null}
        </View>
        {shot.reason ? (
          <Text style={[font.small, { marginTop: 4 }]} numberOfLines={2}>
            {shot.reason}
          </Text>
        ) : null}
        <Text style={[font.tiny, { marginTop: 2 }]}>
          App said {shot.outcome} · {fmtConfidence(shot.outcome_confidence)}
        </Text>
      </View>
      <Ionicons name="chevron-forward" size={18} color={colors.textFaint} />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    paddingVertical: space.md,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  thumb: {
    width: 64,
    height: 48,
    borderRadius: radius.sm,
    backgroundColor: colors.surfaceAlt,
    overflow: 'hidden',
    alignItems: 'center',
    justifyContent: 'center',
  },
  top: { flexDirection: 'row', alignItems: 'center', gap: space.sm, flexWrap: 'wrap' },
});
