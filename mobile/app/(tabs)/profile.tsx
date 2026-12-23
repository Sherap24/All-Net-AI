import { Ionicons } from '@expo/vector-icons';
import { router } from 'expo-router';
import React, { useEffect, useState } from 'react';
import { Pressable, Switch, Text, View } from 'react-native';
import { api } from '../../src/api/client';
import type { PlanInfo, PlansResponse } from '../../src/api/types';
import { useAuth } from '../../src/auth/AuthContext';
import { Button, Card, Chip, ErrorBanner, Screen, SectionTitle } from '../../src/components/ui';
import { confirmAsync } from '../../src/lib/dialogs';
import { GOAL_OPTIONS, type DailyGoal } from '../../src/lib/prefs';
import { useDailyGoal } from '../../src/lib/useDailyGoal';
import { Segmented } from '../../src/components/Segmented';
import { colors, font, space } from '../../src/theme';

const FEATURE_LABELS: Record<string, string> = {
  upload_analysis: 'Upload & analyze sessions',
  session_history: 'Unlimited session history',
  basic_insights: 'Attempts, makes, misses & make %',
  shot_review: 'Review and correct shots',
  form_metrics: 'Form metrics per shot',
  trends: 'Multi-session trends',
  shot_clips: 'Shot clips & annotated video',
  advanced_insights: 'Advanced insights',
};

function featureText(f: PlanInfo['features'][number]): string {
  if (typeof f === 'string') return FEATURE_LABELS[f] || f.replace(/_/g, ' ');
  const key = f.key || f.id || '';
  return f.label || f.name || f.description || FEATURE_LABELS[key] || key.replace(/_/g, ' ');
}

const SOURCE_LABEL: Record<string, string> = { beta: 'Beta', trial: 'Trial', override: 'Granted', free: '' };

export default function Profile() {
  const { user, setUser, logout } = useAuth();
  const [plans, setPlans] = useState<PlansResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [goal, setGoal] = useDailyGoal();

  useEffect(() => {
    api.plans().then(setPlans).catch(() => setPlans(null));
  }, []);

  if (!user) {
    return (
      <Screen testID="screen-profile">
        <Text style={font.h1}>You're offline</Text>
        <Text style={[font.body, { color: colors.textMuted, marginTop: space.sm, marginBottom: space.xl }]}>
          Your profile loads once this phone can reach the server.
        </Text>
        <View style={{ gap: space.md }}>
          <Button testID="profile-server" title="Server" variant="secondary" onPress={() => router.push('/server')} />
          <Button testID="profile-logout" title="Log out" icon="log-out-outline" variant="secondary" onPress={() => void logout()} />
        </View>
      </Screen>
    );
  }

  const planName = user.plan === 'pro' ? 'Pro' : 'Free';
  const src = SOURCE_LABEL[user.plan_source] || '';
  const badge = src ? `${planName} · ${src}` : planName;

  const toggleTraining = async (v: boolean) => {
    setSaving(true);
    setError(null);
    try {
      setUser(await api.updateMe({ consent_training: v }));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  const onLogout = async () => {
    await logout();
  };

  const onDelete = async () => {
    const ok = await confirmAsync(
      'Delete your account?',
      'This permanently deletes your account, all sessions, corrections and stored files. This cannot be undone.',
      'Delete account',
      true,
    );
    if (!ok) return;
    setDeleting(true);
    try {
      await api.deleteMe();
      await logout();
    } catch (e) {
      setError((e as Error).message);
      setDeleting(false);
    }
  };

  return (
    <Screen testID="screen-profile">
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.lg, marginBottom: space.lg }}>
        <View style={{ width: 64, height: 64, borderRadius: 32, backgroundColor: colors.accentDim, alignItems: 'center', justifyContent: 'center' }}>
          <Text style={{ color: colors.accent, fontSize: 26, fontWeight: '900' }}>{(user.display_name || user.email).charAt(0).toUpperCase()}</Text>
        </View>
        <View style={{ flex: 1 }}>
          <Text style={font.h2} testID="profile-name">{user.display_name}</Text>
          <Text style={font.small} testID="profile-email">{user.email}</Text>
          <View style={{ marginTop: 6 }}>
            <Chip text={badge} color={user.plan === 'pro' ? colors.onAccent : colors.text} bg={user.plan === 'pro' ? colors.accent : colors.surfaceAlt} icon={user.plan === 'pro' ? 'star' : undefined} testID="profile-plan-badge" />
          </View>
        </View>
      </View>
      {user.plan_source === 'trial' && user.trial_ends_at ? (
        <Text style={[font.small, { marginBottom: space.md }]}>Pro trial until {new Date(user.trial_ends_at).toLocaleDateString()}</Text>
      ) : null}
      {user.plan_source === 'beta' ? (
        <Text style={[font.small, { marginBottom: space.md }]}>Thanks for testing! Beta users get every Pro feature free.</Text>
      ) : null}

      <ErrorBanner message={error} />

      <SectionTitle>Daily goal</SectionTitle>
      <Card testID="profile-goal">
        <Text style={[font.small, { marginBottom: space.md }]}>
          How many shots you want to take in a day. Pick one you can hit on a busy day. Any workout keeps your streak.
        </Text>
        <Segmented
          label="Shots per day"
          testID="profile-goal-picker"
          options={GOAL_OPTIONS.map((g) => ({ value: String(g), label: String(g) }))}
          value={String(goal)}
          onChange={(v) => {
            if (v) void setGoal(Number(v) as DailyGoal);
          }}
        />
      </Card>

      <SectionTitle>Privacy</SectionTitle>
      <Card>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.md }}>
          <View style={{ flex: 1 }}>
            <Text style={font.body}>Help improve the model</Text>
            <Text style={[font.small, { marginTop: 2 }]}>
              Let All Net AI keep your videos and corrections to train the model. Off = your upload is deleted after analysis. A marked-up copy and shot clips stay until you delete the session.
            </Text>
          </View>
          <Switch
            testID="profile-training-toggle"
            accessibilityLabel="Help improve the model with my videos and corrections"
            value={user.consent_training}
            onValueChange={toggleTraining}
            disabled={saving}
            trackColor={{ true: colors.accent, false: colors.surfaceAlt }}
            thumbColor="#fff"
            {...({ activeThumbColor: '#fff' } as object)}
          />
        </View>
        <Pressable testID="profile-privacy" accessibilityRole="link" onPress={() => router.push('/privacy')} style={{ marginTop: space.sm, minHeight: 48, justifyContent: 'center' }}>
          <Text style={{ color: colors.accent }}>Privacy & beta terms</Text>
        </Pressable>
      </Card>

      {plans ? (
        <>
          <SectionTitle>Plans</SectionTitle>
          <View style={{ flexDirection: 'row', gap: space.md, flexWrap: 'wrap' }} testID="profile-plans">
            {plans.plans.map((p) => {
              const current = p.id === user.plan;
              return (
                <Card key={p.id} style={{ flex: 1, minWidth: 240, borderColor: current ? colors.accent : colors.border }}>
                  <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: space.sm }}>
                    <Text style={font.h3}>{p.name}</Text>
                    {current ? <Chip text="Your plan" color={colors.accent} bg={colors.accentDim} /> : null}
                  </View>
                  {p.features.map((f, i) => (
                    <View key={i} style={{ flexDirection: 'row', gap: space.sm, paddingVertical: 3 }}>
                      <Ionicons name="checkmark" size={16} color={p.id === 'pro' ? colors.accent : colors.made} />
                      <Text style={[font.small, { color: colors.text, flex: 1 }]}>{featureText(f)}</Text>
                    </View>
                  ))}
                </Card>
              );
            })}
          </View>
          {plans.beta_all_pro ? <Text style={[font.tiny, { marginTop: space.sm }]}>During the beta everyone gets Pro. No payment needed.</Text> : null}
        </>
      ) : null}

      <SectionTitle>Account</SectionTitle>
      <View style={{ gap: space.md }}>
        <Button testID="profile-sample" title="Open the sample workout" variant="secondary" onPress={() => router.push('/sample')} />
        <Button testID="profile-server" title="Server" variant="secondary" onPress={() => router.push('/server')} />
        <Button testID="profile-logout" title="Log out" icon="log-out-outline" variant="secondary" onPress={onLogout} />
        <Button testID="profile-delete" title="Delete account" icon="trash-outline" variant="danger" onPress={onDelete} loading={deleting} />
      </View>
    </Screen>
  );
}
