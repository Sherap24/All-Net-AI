import React from 'react';
import { Text, View } from 'react-native';
import { colors, font, space } from '../../theme';
import { Button } from '../ui';

/** The server can't be reached; says when the next try is and what is safe meanwhile. */
export function Offline({ retryMs, onRetry, note }: { retryMs: number; onRetry: () => void; note: string }) {
  return (
    <View testID="server-unreachable" accessibilityLiveRegion="polite" style={{ marginTop: space.xl }}>
      <Text style={[font.h3, { color: colors.warn }]}>Can't reach the server</Text>
      <Text style={[font.body, { color: colors.textMuted, marginTop: space.xs }]}>
        {note} Trying again in {Math.max(1, Math.round(retryMs / 1000))} seconds.
      </Text>
      <Button testID="poll-now" title="Check now" variant="secondary" onPress={onRetry} style={{ marginTop: space.md }} />
    </View>
  );
}
