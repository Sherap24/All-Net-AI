import { useEvent } from 'expo';
import { useVideoPlayer, VideoView, type VideoSource } from 'expo-video';
import React, { useEffect, useState } from 'react';
import { AppState, Image, ImageSourcePropType, Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import { colors, font } from '../../theme';
import { frameClip } from './framing';

/** One looping, silent clip. Tap to play it again from the start. */
export function FilmPlayer({
  clip,
  poster,
  slow,
  rim,
  close,
  portrait,
  label,
  onError,
}: {
  clip: VideoSource;
  poster: ImageSourcePropType | null;
  slow: boolean;
  /** Where the rim is, as a fraction of the clip. */
  rim: { x: number; y: number } | null;
  /** Close-up on the rim. */
  close: boolean;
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

  // A clip on its side fits the frame whole, and has no rim to look for.
  const f = portrait && size.w > 0 ? frameClip(size, rim, close) : null;
  // Moved and scaled rather than laid out larger, so the switch to the close-up is instant. Scaling is around the centre.
  const place = f
    ? { left: 0, top: 0, width: f.w, height: f.h, transform: [{ translateX: f.x + (f.w * (f.zoom - 1)) / 2 }, { translateY: f.y + (f.h * (f.zoom - 1)) / 2 }, { scale: f.zoom }] }
    : StyleSheet.absoluteFill;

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
      <View style={[styles.clip, place]}>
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
  clip: { position: 'absolute' },
  fill: { width: '100%', height: '100%' },
  error: { ...StyleSheet.absoluteFill as object, alignItems: 'center', justifyContent: 'center', padding: 40, backgroundColor: colors.surface },
});
