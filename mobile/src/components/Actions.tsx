import React from 'react';
import { View } from 'react-native';
import { Button, type IconName } from './ui';

export interface DockAction {
  title: string;
  onPress: () => void;
  testID: string;
  icon?: IconName;
}

/** A screen's actions: the one volt button, and a quieter second choice. Side by side with `row`. */
export function Actions({ primary, secondary, row }: { primary: DockAction; secondary?: DockAction; row?: boolean }) {
  const main = <Button key="p" testID={primary.testID} title={primary.title} icon={primary.icon} onPress={primary.onPress} style={row ? { flex: 1 } : undefined} />;
  const other = secondary ? (
    <Button key="s" testID={secondary.testID} title={secondary.title} icon={secondary.icon} variant="secondary" onPress={secondary.onPress} style={row ? { flex: 1 } : undefined} />
  ) : null;
  return <View style={{ flexDirection: row ? 'row' : 'column', gap: 10 }}>{row ? [other, main] : [main, other]}</View>;
}
