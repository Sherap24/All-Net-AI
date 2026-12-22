import { VideoView, type VideoPlayer } from 'expo-video';
import React, { useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { closeUp, fit, type Rim, type Size } from '../../film/model';
import { font } from '../../theme';

/** The video, whole or close on the rim. `children` gets the picture's place on screen, for drawing on it. */
export function FilmStage({
  player,
  status,
  picture,
  rim,
  children,
}: {
  player: VideoPlayer;
  status: string;
  picture: Size;
  /** Set to come in close on it. */
  rim: Rim | null;
  children?: (at: { left: number; top: number } & Size) => React.ReactNode;
}) {
  const [view, setView] = useState<Size>({ w: 0, h: 0 });
  const z = rim ? closeUp(rim, picture, view) : null;
  const c = fit(picture, view);
  return (
    <View style={styles.stage} onLayout={(e) => setView({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })} testID="film-stage">
      <View style={[StyleSheet.absoluteFill, z ? { transform: [{ translateX: z.x }, { translateY: z.y }, { scale: z.scale }] } : null]}>
        {/* A texture, because Android can't scale the default kind of video surface. */}
        <VideoView player={player} style={styles.fill} contentFit="contain" nativeControls={false} surfaceType="textureView" pointerEvents="none" />
      </View>
      {children && view.w > 0 ? children({ ...c, left: (view.w - c.w) / 2, top: (view.h - c.h) / 2 }) : null}
      {status === 'error' ? (
        <View style={styles.error} testID="film-error">
          <Text style={[font.body, { textAlign: 'center' }]}>This phone can't play this video. It may have been cut off while recording.</Text>
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  stage: { flex: 1, overflow: 'hidden', backgroundColor: 'black' },
  fill: { width: '100%', height: '100%' },
  error: { position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, alignItems: 'center', justifyContent: 'center', padding: 40, backgroundColor: 'black' },
});
