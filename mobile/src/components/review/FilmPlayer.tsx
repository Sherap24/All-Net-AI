import { useEvent } from 'expo';
import { useVideoPlayer, VideoView, type VideoSource } from 'expo-video';
import React, { useEffect, useState } from 'react';
import { AppState, Image, ImageSourcePropType, Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import { colors, font } from '../../theme';

/** One looping, silent clip. Tap to play it again from the start. */
export function FilmPlayer({
  clip,
  poster,
  slow,
  zoom,
  portrait,
  label,
  onError,
}: {
  clip: VideoSource;
  poster: ImageSourcePropType | null;
  slow: boolean;
  /** Point to zoom in on, as a fraction of the frame. */
  zoom: { x: number; y: number } | null;
  portrait: boolean;
  label: string;
  onError?: () => void;
}) {
  const player = useVideoPlayer(clip, (p) => {
    p.loop = true;
    p.muted = true;
    p.play();
  });
  const { status } = useEvent(player, 'statusChange', { status: player.status });
  const [size, setSize] = useState({ w: 0, h: 0 });

  useEffect(() => {
    player.playbackRate = slow ? 0.35 : 1;
  }, [player, slow, status]);

  // In a browser the player has no video element yet when it is set up, so that play() does nothing.
  useEffect(() => {
    if (Platform.OS === 'web') player.play();
  }, [player]);

  // Pick the clip up again after a call or the home screen.
  useEffect(() => {
    const sub = AppState.addEventListener('change', (s) => {
      if (s === 'active') player.play();
    });
    return () => sub.remove();
  }, [player]);

  useEffect(() => {
    if (status === 'error') onError?.();
  }, [status, onError]);

  const Z = 2.4;
  const transform = zoom
    ? [
        // Keeps the frame covered while centring the rim as far as possible.
        { translateX: Math.max(-1, Math.min(1, (0.5 - zoom.x) * Z / ((Z - 1) / 2))) * ((Z - 1) / 2) * size.w },
        { translateY: Math.max(-1, Math.min(1, (0.42 - zoom.y) * Z / ((Z - 1) / 2))) * ((Z - 1) / 2) * size.h },
        { scale: Z },
      ]
    : [];

  return (
    <Pressable
      testID="review-clip"
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityHint="Plays the clip again"
      onPress={() => {
        player.currentTime = 0;
        player.play();
      }}
      style={[StyleSheet.absoluteFill, { overflow: 'hidden' }]}
      onLayout={(e) => setSize({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })}
    >
      <View style={[StyleSheet.absoluteFill, { transform }]}>
        {status !== 'readyToPlay' && poster ? <Image source={poster} style={[StyleSheet.absoluteFill, styles.fill]} resizeMode={portrait ? 'cover' : 'contain'} blurRadius={2} /> : null}
        <VideoView player={player} style={[StyleSheet.absoluteFill, styles.fill]} contentFit={portrait ? 'cover' : 'contain'} nativeControls={false} surfaceType="textureView" pointerEvents="none" />
      </View>
      {status === 'error' ? (
        <View style={styles.error}>
          <Text style={[font.body, { textAlign: 'center' }]}>This clip won't play. Skip it, or go back and open the session again.</Text>
        </View>
      ) : null}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  fill: { width: '100%', height: '100%' },
  error: { ...StyleSheet.absoluteFill as object, alignItems: 'center', justifyContent: 'center', padding: 40, backgroundColor: colors.surface },
});
