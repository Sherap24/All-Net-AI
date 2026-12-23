import React from 'react';
import { Text, View } from 'react-native';
import { colors, font, space } from '../theme';
import { PlacementDiagram } from './capture/PlacementDiagram';

/** How to set the phone up: one picture and what it can't show. */
export function SetupTips({ title, testID = 'setup-tips' }: { title?: string; testID?: string }) {
  return (
    <View testID={testID}>
      {title ? <Text style={[font.h3, { marginBottom: space.md }]}>{title}</Text> : null}
      <PlacementDiagram />
      <Text style={[font.h3, { marginTop: space.lg }]}>Lean the phone on a bag, side-on to the hoop</Text>
      <Text style={[font.body, { color: colors.textMuted, lineHeight: 22, marginTop: space.xs }]}>
        Keep yourself and the rim in the picture the whole time. Don't hold the phone, and don't film into the sun.
      </Text>
    </View>
  );
}
