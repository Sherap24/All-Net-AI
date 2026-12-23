import { router } from 'expo-router';
import React from 'react';
import { Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import { hostOf } from '../../api/serverUrl';
import { colors, font, space } from '../../theme';
import { Button } from '../ui';
import { useServer } from './useServer';

/** Shown in place of anything that needs a server when there is none. */
export function NoServer({ title = 'No server yet' }: { title?: string }) {
  return (
    <View testID="no-server">
      <Text style={font.h1}>{title}</Text>
      <Text style={[font.body, styles.body]}>
        Accounts and recording need an All Net AI server, and this copy of the app is not connected to one. If you were
        given an address, enter it here.
      </Text>
      <Button testID="no-server-connect" title="Connect to a server" onPress={() => router.push('/server')} />
      <Text style={[font.body, styles.body, { marginTop: space.xxl }]}>
        The sample workout works without one. Its shots are made up, and nothing leaves your phone.
      </Text>
      <Button testID="no-server-sample" title="Open the sample workout" variant="secondary" onPress={() => router.push('/sample')} />
    </View>
  );
}

/** "Connected to host" with a way to change it. Hidden on the web unless a tester picked the server. */
export function ServerLine() {
  const { origin, source } = useServer();
  if (origin === null || (Platform.OS === 'web' && source !== 'saved')) return null;
  return (
    <Pressable
      testID="server-line"
      accessibilityRole="link"
      accessibilityLabel={`Connected to ${hostOf(origin)}. Change server`}
      onPress={() => router.push('/server')}
      style={styles.line}
    >
      <Text style={[font.small, { textAlign: 'center' }]}>
        Connected to {hostOf(origin)}. <Text style={styles.link}>Change</Text>
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  body: { color: colors.textMuted, lineHeight: 22, marginTop: space.sm, marginBottom: space.lg },
  line: { minHeight: 48, justifyContent: 'center', marginTop: space.sm },
  link: { color: colors.text, textDecorationLine: 'underline' },
});
