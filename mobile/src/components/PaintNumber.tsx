import React from 'react';
import { Text, type TextProps } from 'react-native';
import { display } from '../theme';

/** A painted stencil number. The stencil 4 reads as a 1 from a distance, so 4 uses the solid face. */
export function PaintNumber({ children, style, ...rest }: Omit<TextProps, 'children'> & { children: string }) {
  return (
    <Text allowFontScaling={false} {...rest} style={[{ fontFamily: display.paint, includeFontPadding: false }, style]}>
      {children.split(/(4)/).filter(Boolean).map((part, i) =>
        part === '4' ? <Text key={i} style={{ fontFamily: display.heavy }}>4</Text> : part,
      )}
    </Text>
  );
}
