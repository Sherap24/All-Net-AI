import { Ionicons } from '@expo/vector-icons';
import { router } from 'expo-router';
import React from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { Button, Screen } from '../../src/components/ui';
import { colors, font, space } from '../../src/theme';

const POINTS: Array<{ icon: React.ComponentProps<typeof Ionicons>['name']; text: string }> = [
  { icon: 'videocam', text: 'Record a shooting session with your phone on a fixed stand.' },
  { icon: 'analytics', text: 'Get every shot tagged made, missed or uncertain, with reasons.' },
  { icon: 'trending-up', text: 'Track your make % session after session.' },
];

export default function Welcome() {
  return (
    <Screen testID="screen-welcome" edges={['top', 'bottom']}>
      <View style={styles.hero}>
        <View style={styles.logo}>
          <Ionicons name="basketball" size={44} color={colors.accent} />
        </View>
        <Text style={styles.brand}>All Net AI</Text>
        <Text style={[font.body, { color: colors.textMuted, textAlign: 'center', marginTop: space.sm }]}>
          Your shooting sessions, tracked shot by shot.
        </Text>
        <View style={styles.beta}>
          <Text style={{ color: colors.accent, fontWeight: '700', fontSize: 12 }}>BETA · early testers get Pro free</Text>
        </View>
      </View>
      <View style={{ gap: space.md, marginBottom: space.xxl }}>
        {POINTS.map((p) => (
          <View key={p.text} style={styles.point}>
            <Ionicons name={p.icon} size={22} color={colors.accent} />
            <Text style={[font.body, { flex: 1 }]}>{p.text}</Text>
          </View>
        ))}
      </View>
      <Button testID="welcome-signup" title="Create account" onPress={() => router.push('/signup')} />
      <Button
        testID="welcome-login"
        title="I already have an account"
        variant="secondary"
        onPress={() => router.push('/login')}
        style={{ marginTop: space.md }}
      />
      <Pressable testID="welcome-privacy" accessibilityRole="link" onPress={() => router.push('/privacy')} style={{ marginTop: space.xl }}>
        <Text style={[font.small, { textAlign: 'center', textDecorationLine: 'underline' }]}>Privacy & beta terms</Text>
      </Pressable>
    </Screen>
  );
}

const styles = StyleSheet.create({
  hero: { alignItems: 'center', marginTop: space.xxl * 1.5, marginBottom: space.xxl },
  logo: {
    width: 84,
    height: 84,
    borderRadius: 42,
    backgroundColor: colors.accentDim,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: space.lg,
  },
  brand: { fontSize: 36, fontWeight: '900', color: colors.text, letterSpacing: -0.5 },
  beta: { marginTop: space.lg, backgroundColor: colors.accentDim, paddingHorizontal: 12, paddingVertical: 5, borderRadius: 999 },
  point: {
    flexDirection: 'row',
    gap: space.md,
    alignItems: 'center',
    backgroundColor: colors.surface,
    padding: space.lg,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colors.border,
  },
});
