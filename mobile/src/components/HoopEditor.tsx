import React, { useRef, useState } from 'react';
import { GestureResponderEvent, Image, LayoutChangeEvent, Platform, StyleSheet, useWindowDimensions, View } from 'react-native';
import Svg, { Circle, Line } from 'react-native-svg';
import type { HoopBox } from '../api/types';
import { colors, radius } from '../theme';
import {
  boxFrom,
  Corner,
  cornerOf,
  CORNERS,
  finishBox,
  fitFrame,
  handleCenter,
  hitHandle,
  opposite,
  Point,
  toDisplay,
  toFrame,
} from './capture/box';

interface Props {
  frameUrl: string;
  frameW: number;
  frameH: number;
  box: HoopBox | null; // full-frame pixel coords
  onChange: (b: HoopBox) => void;
  /** The box while a finger is moving it, then null. */
  onDraft?: (b: HoopBox | null) => void;
  onFrameError?: () => void;
  maxHeight?: number;
}

/** Less than this is a tap, not a new box. Handles follow the finger almost at once. */
const MIN_DRAG = 6;
const MIN_NUDGE = 1;

interface Gesture {
  corner: Corner | null; // null: drawing a new box
  touch: string | number;
  page: Point;
  origin: Point; // display coords of the point being moved
  anchor: Point; // frame coords of the corner that stays put
}

/**
 * The preview frame, scaled to fit, with the rim box on top. Drag on the picture to draw a new box,
 * or drag a corner handle to adjust it. Everything is kept in full-frame pixels, so rotating the
 * phone or resizing the window never moves the box on the picture.
 */
export function HoopEditor({ frameUrl, frameW, frameH, box, onChange, onDraft, onFrameError, maxHeight = 460 }: Props) {
  const [containerW, setContainerW] = useState(0);
  const [draft, setDraftState] = useState<HoopBox | null>(null);
  const draftRef = useRef<HoopBox | null>(null);
  const gesture = useRef<Gesture | null>(null);
  const { height: windowH } = useWindowDimensions();

  const frame = { w: frameW, h: frameH };
  const disp = fitFrame(frame, containerW, Math.max(200, Math.min(maxHeight, windowH * 0.6)));

  const setDraft = (b: HoopBox | null) => {
    draftRef.current = b;
    setDraftState(b);
    onDraft?.(b);
  };

  const grant = (e: GestureResponderEvent) => {
    const { locationX, locationY, pageX, pageY, identifier } = e.nativeEvent;
    const at = { x: locationX, y: locationY };
    const corner = hitHandle(at, box, frame, disp);
    gesture.current = {
      corner,
      touch: identifier,
      page: { x: pageX, y: pageY },
      // A handle moves by as much as the finger does; the corner never jumps under the thumb.
      origin: corner && box ? toDisplay(cornerOf(box, corner), frame, disp) : at,
      anchor: corner && box ? cornerOf(box, opposite(corner)) : toFrame(at, frame, disp),
    };
    // `true` stops the ScrollView around us from taking the touch over on Android.
    return true;
  };

  const move = (e: GestureResponderEvent) => {
    const g = gesture.current;
    const n = e.nativeEvent;
    if (!g || n.identifier !== g.touch) return;
    // Page distance, not locationX: that one is relative to whatever view is under the finger.
    const dx = n.pageX - g.page.x;
    const dy = n.pageY - g.page.y;
    if (!draftRef.current && Math.hypot(dx, dy) < (g.corner ? MIN_NUDGE : MIN_DRAG)) return;
    setDraft(boxFrom(g.anchor, toFrame({ x: g.origin.x + dx, y: g.origin.y + dy }, frame, disp)));
  };

  const release = () => {
    const d = draftRef.current;
    gesture.current = null;
    setDraft(null);
    const done = d && finishBox(d, frame);
    if (done) onChange(done);
  };

  const cancel = () => {
    gesture.current = null;
    setDraft(null);
  };

  const shown = draft ?? box;
  const tl = shown ? toDisplay({ x: shown.x1, y: shown.y1 }, frame, disp) : null;
  const br = shown ? toDisplay({ x: shown.x2, y: shown.y2 }, frame, disp) : null;

  return (
    <View onLayout={(e: LayoutChangeEvent) => setContainerW(e.nativeEvent.layout.width)} style={{ width: '100%', alignItems: 'center' }}>
      {containerW > 0 ? (
        <View
          testID="hoop-canvas"
          accessibilityLabel="Frame from your video. Drag to draw a box around the rim, or drag a corner handle to adjust it."
          style={[styles.canvas, Platform.OS === 'web' ? webCanvas : null, { width: disp.w, height: disp.h }]}
          onStartShouldSetResponder={() => true}
          onMoveShouldSetResponder={() => true}
          onResponderTerminationRequest={() => false}
          onResponderGrant={grant}
          onResponderMove={move}
          onResponderRelease={release}
          onResponderTerminate={cancel}
        >
          <Image
            source={{ uri: frameUrl }}
            style={{ width: disp.w, height: disp.h }}
            resizeMode="stretch"
            pointerEvents="none"
            onError={onFrameError}
            testID="hoop-frame"
          />
          {shown && tl && br ? (
            <>
              <View
                pointerEvents="none"
                testID="hoop-box"
                // The outline sits just outside the box, so it never covers the rim's edges.
                style={[styles.box, { left: tl.x - 2, top: tl.y - 2, width: br.x - tl.x + 4, height: br.y - tl.y + 4 }]}
              />
              {/* Handles are drawn here and hit-tested in grant(): 48dp circles outside each corner. */}
              <View pointerEvents="none" style={StyleSheet.absoluteFill} testID="hoop-handles">
                <Svg width={disp.w} height={disp.h}>
                  {CORNERS.map((c) => {
                    const p = toDisplay(cornerOf(shown, c), frame, disp);
                    const h = handleCenter(shown, c, frame, disp);
                    return (
                      <React.Fragment key={c}>
                        <Line x1={p.x} y1={p.y} x2={h.x} y2={h.y} stroke={colors.accent} strokeWidth={2} />
                        <Circle cx={h.x} cy={h.y} r={9} fill={colors.accent} stroke={colors.onAccent} strokeWidth={2} />
                      </React.Fragment>
                    );
                  })}
                </Svg>
              </View>
            </>
          ) : null}
        </View>
      ) : (
        <View style={{ height: 200 }} />
      )}
    </View>
  );
}

// Keeps a finger drag on the picture from scrolling the page in mobile browsers.
const webCanvas = { cursor: 'crosshair', touchAction: 'none', userSelect: 'none' } as object;

const styles = StyleSheet.create({
  canvas: { position: 'relative', backgroundColor: colors.surface, borderRadius: radius.md, overflow: 'hidden' },
  box: { position: 'absolute', borderWidth: 2, borderColor: colors.accent, borderRadius: 2 },
});
