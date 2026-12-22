import { router } from 'expo-router';
import React, { useState } from 'react';
import { KeyboardAvoidingView, Platform, Pressable, Text } from 'react-native';
import { useAuth } from '../../src/auth/AuthContext';
import { hostOf } from '../../src/api/serverUrl';
import { NoServer, ServerLine } from '../../src/components/capture/NoServer';
import { useServer } from '../../src/components/capture/useServer';
import { Button, Checkbox, ErrorBanner, Field, Screen } from '../../src/components/ui';
import { colors, font, space } from '../../src/theme';

const MIN_AGE = 13;

export default function Signup() {
  const { signup } = useAuth();
  const server = useServer();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [name, setName] = useState('');
  const [birthYear, setBirthYear] = useState('');
  const [consentAnalysis, setConsentAnalysis] = useState(false);
  const [consentTraining, setConsentTraining] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldErr, setFieldErr] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    if (busy) return;
    const fe: Record<string, string> = {};
    const year = Number(birthYear);
    const nowYear = new Date().getFullYear();
    if (!/^\S+@\S+\.\S+$/.test(email.trim())) fe.email = 'Enter a valid email.';
    if (password.length < 8) fe.password = 'At least 8 characters.';
    if (!name.trim()) fe.name = 'Tell us what to call you.';
    if (!/^\d{4}$/.test(birthYear) || year < 1900 || year > nowYear) fe.birthYear = 'Enter a 4-digit year.';
    setFieldErr(fe);
    if (Object.keys(fe).length) return;
    if (nowYear - year < MIN_AGE) {
      setError('You must be 13 or older to join the beta.');
      return;
    }
    if (!consentAnalysis) {
      setError('Please allow All Net AI to analyze your videos. The app cannot work without it.');
      return;
    }
    setError(null);
    setBusy(true);
    try {
      await signup({
        email: email.trim(),
        password,
        display_name: name.trim(),
        birth_year: year,
        consent_analysis: true,
        consent_training: consentTraining,
      });
      // Root layout guard swaps to the tabs.
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (server.origin === null) {
    return (
      <Screen testID="screen-signup" edges={[]}>
        <NoServer title="An account needs a server" />
      </Screen>
    );
  }

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <Screen testID="screen-signup" edges={[]}>
        <Text style={font.h1}>Create your account</Text>
        <Text style={[font.small, { marginTop: space.xs, marginBottom: space.xl }]}>Beta testers get every Pro feature free.</Text>
        <ErrorBanner message={error} testID="signup-error" />
        <Field label="Email" testID="signup-email" value={email} onChangeText={setEmail} autoCapitalize="none" keyboardType="email-address" autoComplete="email" error={fieldErr.email} />
        <Field label="Password" testID="signup-password" value={password} onChangeText={setPassword} secureTextEntry autoComplete="new-password" hint="At least 8 characters" error={fieldErr.password} />
        <Field label="Display name" testID="signup-name" value={name} onChangeText={setName} autoComplete="name" error={fieldErr.name} />
        <Field
          label="Birth year"
          testID="signup-birth-year"
          value={birthYear}
          onChangeText={(t) => setBirthYear(t.replace(/\D/g, '').slice(0, 4))}
          keyboardType="number-pad"
          placeholder="2004"
          hint="You must be 13 or older. We only store the year."
          error={fieldErr.birthYear}
        />
        <Checkbox
          testID="signup-consent-analysis"
          checked={consentAnalysis}
          onChange={setConsentAnalysis}
          label="Analyze my videos (required)"
          description={`We process your uploads on ${server.source === 'saved' ? hostOf(server.origin) : 'our server'} to find your shots. Your upload is deleted afterwards unless you also turn on the option below. A marked-up copy and short shot clips stay until you delete the session.`}
        />
        <Checkbox
          testID="signup-consent-training"
          checked={consentTraining}
          onChange={setConsentTraining}
          label="Help improve the model by letting All Net AI use my videos and corrections for training"
          description="Optional. If on, we keep your full videos and corrections to retrain the model. You can turn this off anytime in Profile."
        />
        <Pressable testID="signup-privacy-link" accessibilityRole="link" onPress={() => router.push('/privacy')} style={{ minHeight: 48, justifyContent: 'center', marginVertical: space.xs }}>
          <Text style={{ color: colors.accent, textDecorationLine: 'underline' }}>Read the privacy & beta terms</Text>
        </Pressable>
        <Button testID="signup-submit" title="Create account" onPress={submit} loading={busy} style={{ marginTop: space.sm }} />
        <Button testID="signup-to-login" title="I already have an account" variant="ghost" onPress={() => router.replace('/login')} style={{ marginTop: space.sm }} />
        <ServerLine />
      </Screen>
    </KeyboardAvoidingView>
  );
}
