import { router } from 'expo-router';
import React, { useState } from 'react';
import { KeyboardAvoidingView, Platform, Text } from 'react-native';
import { useAuth } from '../../src/auth/AuthContext';
import { NoServer, ServerLine } from '../../src/components/capture/NoServer';
import { useServer } from '../../src/components/capture/useServer';
import { Button, ErrorBanner, Field, Screen } from '../../src/components/ui';
import { font, space } from '../../src/theme';

export default function Login() {
  const { login } = useAuth();
  const server = useServer();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    if (busy) return;
    if (!email.trim() || !password) {
      setError('Enter your email and password.');
      return;
    }
    setError(null);
    setBusy(true);
    try {
      await login(email.trim(), password);
    } catch (e) {
      const err = e as { status?: number; message: string };
      setError(err.status === 401 ? 'Wrong email or password.' : err.message);
    } finally {
      setBusy(false);
    }
  };

  if (server.origin === null) {
    return (
      <Screen testID="screen-login" edges={[]}>
        <NoServer title="Logging in needs a server" />
      </Screen>
    );
  }

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <Screen testID="screen-login" edges={[]}>
        <Text style={[font.h1, { marginBottom: space.xl }]}>Welcome back</Text>
        <ErrorBanner message={error} testID="login-error" />
        <Field label="Email" testID="login-email" value={email} onChangeText={setEmail} autoCapitalize="none" keyboardType="email-address" autoComplete="email" />
        <Field label="Password" testID="login-password" value={password} onChangeText={setPassword} secureTextEntry autoComplete="current-password" onSubmitEditing={submit} />
        <Button testID="login-submit" title="Log in" onPress={submit} loading={busy} />
        <Button testID="login-to-signup" title="Create an account" variant="ghost" onPress={() => router.replace('/signup')} style={{ marginTop: space.sm }} />
        <ServerLine />
      </Screen>
    </KeyboardAvoidingView>
  );
}
