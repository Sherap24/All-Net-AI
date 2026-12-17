import { useVideoPlayer, VideoView } from 'expo-video';
import React from 'react';
import { View } from 'react-native';
import { colors, radius } from '../theme';

export function VideoClip({ uri, testID, aspect = 16 / 9 }: { uri: string; testID?: string; aspect?: number }) {
  const player = useVideoPlayer(uri, (p) => {
    p.loop = true;
    p.muted = true;
  });
  return (
    <View style={{ width: '100%', aspectRatio: aspect, backgroundColor: '#000', borderRadius: radius.md, overflow: 'hidden', borderColor: colors.border }} testID={testID}>
      <VideoView player={player} style={{ width: '100%', height: '100%' }} contentFit="contain" nativeControls />
    </View>
  );
}
