import React, { useRef, useState } from 'react';
import { GestureResponderEvent, Image, LayoutChangeEvent, StyleSheet, Text, View } from 'react-native';
import type { HoopBox } from '../api/types';
import { colors, radius } from '../theme';

interface Props {
  frameUrl: string;
  frameW: number;
  frameH: number;
  box: HoopBox | null; // full-frame pixel coords
  onChange: (b: HoopBox) => void;
  maxHeight?: number;
}

/**
 * Shows the preview frame scaled to fit and the hoop box on top.
 * Drag anywhere on the image to draw a new box. Coordinates are converted
 * between display pixels and full-frame pixels with frame_w / frame_h.
 */
export function HoopEditor({ frameUrl, frameW, frameH, box, onChange, maxHeight = 460 }: Props) {
  const [containerW, setContainerW] = useState(0);
  const [draft, setDraft] = useState<{ x0: number; y0: number; x1: number; y1: number } | null>(null);
  const start = useRef<{ x: number; y: number } | null>(null);

  const aspect = frameW > 0 && frameH > 0 ? frameW / frameH : 16 / 9;
  let dispW = containerW;
  let dispH = dispW / aspect;
  if (dispH > maxHeight) {
    dispH = maxHeight;
    dispW = dispH * aspect;
  }
  const scale = dispW > 0 ? frameW / dispW : 1; // frame px per display px

  const clampX = (x: number) => Math.max(0, Math.min(dispW, x));
  const clampY = (y: number) => Math.max(0, Math.min(dispH, y));

  const onLayout = (e: LayoutChangeEvent) => setContainerW(e.nativeEvent.layout.width);

  const grant = (e: GestureResponderEvent) => {
    const { locationX, locationY } = e.nativeEvent;
    start.current = { x: clampX(locationX), y: clampY(locationY) };
    setDraft({ x0: start.current.x, y0: start.current.y, x1: start.current.x, y1: start.current.y });
  };
  const move = (e: GestureResponderEvent) => {
    if (!start.current) return;
    const { locationX, locationY } = e.nativeEvent;
    setDraft({ x0: start.current.x, y0: start.current.y, x1: clampX(locationX), y1: clampY(locationY) });
  };
  const release = () => {
    const d = draft;
    start.current = null;
    setDraft(null);
    if (!d) return;
    const x1 = Math.min(d.x0, d.x1);
    const x2 = Math.max(d.x0, d.x1);
    const y1 = Math.min(d.y0, d.y1);
    const y2 = Math.max(d.y0, d.y1);
    if (x2 - x1 < 6 || y2 - y1 < 6) return; // a tap, not a drag
    onChange({
      x1: Math.round(x1 * scale),
      y1: Math.round(y1 * scale),
      x2: Math.round(x2 * scale),
      y2: Math.round(y2 * scale),
    });
  };

  let shown: { left: number; top: number; width: number; height: number } | null = null;
  if (draft) {
    shown = {
      left: Math.min(draft.x0, draft.x1),
      top: Math.min(draft.y0, draft.y1),
      width: Math.abs(draft.x1 - draft.x0),
      height: Math.abs(draft.y1 - draft.y0),
    };
  } else if (box && dispW > 0) {
    shown = {
      left: box.x1 / scale,
      top: box.y1 / scale,
      width: (box.x2 - box.x1) / scale,
      height: (box.y2 - box.y1) / scale,
    };
  }

  return (
    <View onLayout={onLayout} style={{ width: '100%', alignItems: 'center' }}>
      {containerW > 0 ? (
        <View
          testID="hoop-canvas"
          accessibilityLabel="Preview frame. Drag to draw a box around the rim."
          style={[styles.canvas, { width: dispW, height: dispH }]}
          onStartShouldSetResponder={() => true}
          onMoveShouldSetResponder={() => true}
          onResponderTerminationRequest={() => false}
          onResponderGrant={grant}
          onResponderMove={move}
          onResponderRelease={release}
        >
          <Image
            source={{ uri: frameUrl }}
            style={{ width: dispW, height: dispH }}
            resizeMode="contain"
            pointerEvents="none"
            testID="hoop-frame"
          />
          {shown ? (
            <View
              pointerEvents="none"
              testID="hoop-box"
              style={[styles.box, { left: shown.left, top: shown.top, width: shown.width, height: shown.height }]}
            >
              {!draft ? <Text style={styles.boxLabel}>RIM</Text> : null}
            </View>
          ) : null}
        </View>
      ) : (
        <View style={{ height: 200 }} />
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  canvas: { position: 'relative', backgroundColor: '#000', borderRadius: radius.md, overflow: 'hidden', cursor: 'crosshair' } as never,
  box: {
    position: 'absolute',
    borderWidth: 3,
    borderColor: colors.accent,
    backgroundColor: 'rgba(255,122,26,0.15)',
    borderRadius: 4,
  },
  boxLabel: {
    position: 'absolute',
    top: -20,
    left: -3,
    backgroundColor: colors.accent,
    color: colors.onAccent,
    fontSize: 11,
    fontWeight: '800',
    paddingHorizontal: 5,
    paddingVertical: 1,
    borderRadius: 3,
    overflow: 'hidden',
  },
});
