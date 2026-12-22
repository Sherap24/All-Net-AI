import { router } from 'expo-router';
import React, { useState } from 'react';
import { KeyboardAvoidingView, Platform, StyleSheet, Text } from 'react-native';
import { ALLOW_HTTP, BUILD_ORIGIN, checkAddress, checkHealth } from '../src/api/config';
import { hostOf } from '../src/api/serverUrl';
import { useAuth } from '../src/auth/AuthContext';
import { useServer } from '../src/components/capture/useServer';
import { Button, Field, Screen } from '../src/components/ui';
import { confirmAsync } from '../src/lib/dialogs';
import { colors, font, space } from '../src/theme';

/** For testers: which server this copy of the app talks to. */
export default function ServerScreen() {
  const { token, connectServer, disconnectServer } = useAuth();
  const { origin, source } = useServer();
  const [url, setUrl] = useState(source === 'saved' && origin ? origin : '');
  const [fieldErr, setFieldErr] = useState<string | null>(null);
  const [result, setResult] = useState<{ good: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    if (busy) return;
    setResult(null);
    const r = checkAddress(url);
    setFieldErr(r.ok ? null : r.message);
    if (!r.ok) return;
    setBusy(true);
    try {
      const h = await checkHealth(r.origin);
      if (!h.ok) {
        setResult({ good: false, text: `${h.message} Not saved.` });
        return;
      }
      if (token && r.origin !== origin) {
        const ok = await confirmAsync('Switch server?', 'You will be signed out. Your account and sessions stay on the old server.', 'Switch');
        if (!ok) return;
      }
      await connectServer(r.origin);
      setUrl(r.origin);
      setResult({ good: true, text: `Connected. ${hostOf(r.origin)} answered.` });
    } catch {
      setResult({ good: false, text: 'The address could not be saved on this phone.' });
    } finally {
      setBusy(false);
    }
  };

  const clear = async () => {
    if (token) {
      const ok = await confirmAsync('Forget this server?', 'You will be signed out. Your account and sessions stay on it.', 'Forget');
      if (!ok) return;
    }
    try {
      await disconnectServer();
      setUrl('');
      setFieldErr(null);
      setResult(null);
    } catch {
      setResult({ good: false, text: 'The change could not be saved on this phone.' });
    }
  };

  const now =
    origin === null
      ? 'Not connected to a server.'
      : source === 'saved'
        ? `Using ${hostOf(origin)}.`
        : origin === ''
          ? 'Using the server this page came from.'
          : `Using ${hostOf(origin)}, built into the app.`;

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <Screen testID="screen-server" edges={['bottom']}>
        <Text style={font.h1}>Connect to a server</Text>
        <Text style={[font.body, styles.body]}>
          The server holds your account and analyzes your videos. Only use an address from someone you trust: your videos and
          password go to it.
        </Text>
        <Field
          label="Server address"
          testID="server-url"
          value={url}
          onChangeText={(t) => {
            setUrl(t);
            setFieldErr(null);
            setResult(null);
          }}
          placeholder="https://hoops.example.com"
          autoCapitalize="none"
          autoCorrect={false}
          autoComplete="off"
          keyboardType="url"
          returnKeyType="go"
          onSubmitEditing={save}
          editable={!busy}
          hint={ALLOW_HTTP ? undefined : 'Must start with https://'}
          error={fieldErr}
        />
        <Text testID="server-status" accessibilityLiveRegion="polite" style={[font.body, styles.status, result ? { color: result.good ? colors.accent : colors.danger } : null]}>
          {busy ? 'Asking the server…' : result ? result.text : now}
        </Text>
        <Button testID="server-save" title="Check and save" variant={result?.good ? 'secondary' : 'primary'} onPress={save} loading={busy} />
        {source === 'saved' ? (
          <Button
            testID="server-clear"
            title={BUILD_ORIGIN === null ? 'Forget this server' : "Use the app's own server"}
            variant="secondary"
            onPress={clear}
            disabled={busy}
            style={{ marginTop: space.md }}
          />
        ) : null}
        <Button
          testID="server-done"
          title={result?.good ? 'Continue' : 'Go back'}
          variant={result?.good ? 'primary' : 'ghost'}
          onPress={() => (router.canGoBack() ? router.back() : router.replace(token ? '/' : '/welcome'))}
          style={{ marginTop: space.md }}
        />
      </Screen>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  body: { color: colors.textMuted, lineHeight: 22, marginTop: space.sm, marginBottom: space.xl },
  status: { color: colors.textMuted, marginBottom: space.lg },
});
