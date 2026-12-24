import React from 'react';
import { View } from 'react-native';
import { colors } from '../../theme';

export type TapeMark = 'made' | 'missed' | 'open';

/** Shots in the order they were taken: tall for a make, short for a miss, hollow without a call. */
export function Tape({ marks, height = 44, testID }: { marks: TapeMark[]; height?: number; testID?: string }) {
  // Long workouts have no room for gaps: the marks need the width.
  const gap = marks.length > 90 ? 0 : marks.length > 50 ? 1 : height < 36 ? 2 : 3;
  return (
    <View style={{ flexDirection: 'row', alignItems: 'flex-end', gap, height }} testID={testID}>
      {marks.map((m, i) => (
        <View
          key={i}
          style={[
            { flex: 1, maxWidth: height * 0.32, borderRadius: 1 },
            m === 'made'
              ? { height, backgroundColor: colors.made }
              : m === 'missed'
                ? { height: height * 0.36, backgroundColor: colors.missed }
                : { height: height * 0.64, borderWidth: marks.length > 30 ? 1 : 1.5, borderColor: colors.uncertain },
          ]}
        />
      ))}
    </View>
  );
}
