import React, { useState } from 'react';
import { Image, StyleSheet, Text, View } from 'react-native';
import Svg, { Ellipse, Line, Path, Rect } from 'react-native-svg';
import type { HoopBox } from '../../api/types';
import { colors, font, radius, space } from '../../theme';
import type { Size } from './box';

/** Drawing of a good box: around the rim only. */
function RimDiagram() {
  return (
    <Svg width="100%" height="100%" viewBox="0 0 160 120">
      <Rect x={34} y={8} width={92} height={58} rx={3} fill="none" stroke={colors.textFaint} strokeWidth={3} />
      <Rect x={64} y={32} width={32} height={24} fill="none" stroke={colors.textFaint} strokeWidth={2} />
      <Path
        d="M58 72 L66 106 H94 L102 72 M66 74 L80 106 L94 74 M80 74 L68 104 M80 74 L92 104"
        stroke={colors.textFaint}
        strokeWidth={2}
        fill="none"
      />
      <Line x1={80} y1={62} x2={80} y2={66} stroke={colors.text} strokeWidth={5} />
      <Ellipse cx={80} cy={71} rx={24} ry={5.5} fill="none" stroke={colors.text} strokeWidth={4} />
      <Rect x={52} y={61} width={56} height={20} rx={2} fill="none" stroke={colors.accent} strokeWidth={3} />
    </Svg>
  );
}

/** The current box magnified, so its edges can be checked against the rim. */
function CloseUp({ frameUrl, frame, box }: { frameUrl: string; frame: Size; box: HoopBox }) {
  const [size, setSize] = useState<Size>({ w: 0, h: 0 });
  const bw = box.x2 - box.x1;
  const bh = box.y2 - box.y1;
  // Panel dp per video pixel. Capped so a tiny box doesn't ask for an enormous picture.
  const z = Math.min(3, (size.w * 0.6) / Math.max(1, bw), (size.h * 0.6) / Math.max(1, bh));
  const left = size.w / 2 - ((box.x1 + box.x2) / 2) * z;
  const top = size.h / 2 - ((box.y1 + box.y2) / 2) * z;
  return (
    <View
      style={StyleSheet.absoluteFill}
      onLayout={(e) => setSize({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })}
    >
      {size.w > 0 ? (
        <>
          <Image
            source={{ uri: frameUrl }}
            fadeDuration={0}
            resizeMode="stretch"
            accessible={false}
            style={{ position: 'absolute', left, top, width: frame.w * z, height: frame.h * z }}
          />
          <View
            style={[styles.box, { left: left + box.x1 * z - 2, top: top + box.y1 * z - 2, width: bw * z + 4, height: bh * z + 4 }]}
          />
        </>
      ) : null}
    </View>
  );
}

/** Side by side: what a good box looks like, and the player's own box close up. */
export function RimGuide({ frameUrl, frame, box }: { frameUrl: string; frame: Size; box: HoopBox | null }) {
  return (
    <View style={styles.row}>
      <View style={styles.col}>
        <View
          style={[styles.panel, { padding: space.sm }]}
          accessible
          accessibilityRole="image"
          accessibilityLabel="Diagram: the box fits tightly around the rim, leaving out the backboard and the net."
        >
          <RimDiagram />
        </View>
        <Text style={styles.caption}>Aim for this</Text>
      </View>
      <View style={styles.col}>
        <View
          style={styles.panel}
          testID="hoop-closeup"
          accessible
          accessibilityRole="image"
          accessibilityLabel={box ? 'Your box, magnified' : 'No box yet'}
        >
          {box ? <CloseUp frameUrl={frameUrl} frame={frame} box={box} /> : <Text style={styles.empty}>No box yet</Text>}
        </View>
        <Text style={styles.caption}>Your box, close up</Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', gap: space.md },
  col: { flex: 1 },
  panel: {
    height: 120,
    borderRadius: radius.md,
    backgroundColor: colors.surface,
    overflow: 'hidden',
    justifyContent: 'center',
  },
  caption: { ...font.small, marginTop: 6 },
  empty: { ...font.small, textAlign: 'center' },
  box: { position: 'absolute', borderWidth: 2, borderColor: colors.accent, borderRadius: 2 },
});
